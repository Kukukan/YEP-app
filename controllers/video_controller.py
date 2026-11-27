import threading
from typing import Callable, Optional

from services.video_service import VideoPlayer, read_video_frame


class VideoPlaybackController:
    def __init__(
        self,
        video_service: VideoPlayer,
        schedule: Callable[[int, Callable[[], None]], object],
        on_frame: Callable[[bytes], None],
        on_decode_error: Callable[[], None],
    ):
        self.video_service = video_service
        self.schedule = schedule
        self.on_frame = on_frame
        self.on_decode_error = on_decode_error
        self._process = None
        self._thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()

    def start(self, path: str) -> None:
        self.stop()
        process = self.video_service.start(path)
        self._process = process
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._read_frames,
            args=(process,),
            daemon=True,
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        process = self._process
        self._process = None
        self.video_service.stop(process)

    def _read_frames(self, process) -> None:
        try:
            frame = read_video_frame(process.stdout)
            if frame is None:
                self._report_decode_error(process)
                return

            while self._is_current(process):
                self.schedule(
                    0,
                    lambda current=process, data=frame: self._render_if_current(
                        current,
                        data,
                    ),
                )
                frame = read_video_frame(process.stdout)
                if frame is None:
                    self._report_decode_error(process)
                    return
        except Exception:
            self._report_decode_error(process)

    def _render_if_current(self, process, frame: bytes) -> None:
        if self._is_current(process):
            self.on_frame(frame)

    def _report_decode_error(self, process) -> None:
        if self._is_current(process):
            self.schedule(0, lambda: self._notify_decode_error(process))

    def _notify_decode_error(self, process) -> None:
        if self._is_current(process):
            self.on_decode_error()

    def _is_current(self, process) -> bool:
        return process is self._process and not self._stop_event.is_set()
