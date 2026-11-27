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
        on_finished: Optional[Callable[[], None]] = None,
    ):
        self.video_service = video_service
        self.schedule = schedule
        self.on_frame = on_frame
        self.on_decode_error = on_decode_error
        self.on_finished = on_finished
        self._process = None
        self._thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._resume_event = threading.Event()
        self._resume_event.set()

    @property
    def is_playing(self) -> bool:
        return (
            self._process is not None
            and not self._stop_event.is_set()
            and self._resume_event.is_set()
        )

    @property
    def is_paused(self) -> bool:
        return (
            self._process is not None
            and not self._stop_event.is_set()
            and not self._resume_event.is_set()
        )

    def start(self, path: str) -> None:
        self.stop()
        process = self.video_service.start(path)
        self._process = process
        self._stop_event.clear()
        self._resume_event.set()
        self._thread = threading.Thread(
            target=self._read_frames,
            args=(process,),
            daemon=True,
        )
        self._thread.start()

    def pause(self) -> None:
        if self._process is not None and not self._stop_event.is_set():
            self._resume_event.clear()

    def resume(self) -> None:
        if self._process is not None and not self._stop_event.is_set():
            self._resume_event.set()

    def stop(self) -> None:
        self._stop_event.set()
        self._resume_event.set()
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
                self._resume_event.wait()
                if not self._is_current(process):
                    return
                self.schedule(
                    0,
                    lambda current=process, data=frame: self._render_if_current(
                        current,
                        data,
                    ),
                )
                self._resume_event.wait()
                if not self._is_current(process):
                    return
                frame = read_video_frame(process.stdout)
                if frame is None:
                    if self._completed_successfully(process):
                        self._report_finished(process)
                    else:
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

    def _report_finished(self, process) -> None:
        if self._is_current(process) and self.on_finished:
            self.schedule(0, lambda: self._notify_finished(process))

    def _notify_decode_error(self, process) -> None:
        if self._is_current(process):
            self.on_decode_error()

    def _notify_finished(self, process) -> None:
        if self._is_current(process) and self.on_finished:
            self.on_finished()

    @staticmethod
    def _completed_successfully(process) -> bool:
        try:
            return process.poll() == 0
        except AttributeError:
            return False

    def _is_current(self, process) -> bool:
        return process is self._process and not self._stop_event.is_set()
