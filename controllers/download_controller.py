import os
import threading
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional, Protocol

from domain import Session


@dataclass
class DownloadResult:
    successful_tracks: int
    failed_tracks: List[str]
    last_error: str
    errors: List[str]


class MusicDownloader(Protocol):
    @property
    def available(self) -> bool: ...

    def download_session(
        self,
        session: Session,
        output_folder: str,
        ffmpeg_path: str,
        on_track_progress: Optional[Callable[[str], None]] = None,
    ) -> DownloadResult: ...


class DownloadView(Protocol):
    def show_missing_downloader(self) -> None: ...

    def show_missing_ffmpeg(self) -> None: ...

    def on_download_started(self) -> None: ...

    def on_session_started(self, session: Session) -> None: ...

    def on_download_progress(self, message: str) -> None: ...

    def on_library_updated(self) -> None: ...

    def on_session_downloaded(
        self,
        key: str,
        result: DownloadResult,
        show_popup: bool,
    ) -> None: ...

    def on_all_sessions_downloaded(self) -> None: ...

    def on_download_failed(self, error: Exception) -> None: ...

    def on_download_finished(self) -> None: ...


class DownloadController:
    def __init__(
        self,
        service_provider: Callable[[], MusicDownloader],
        sessions: Dict[str, Session],
        music_root: str,
        ffmpeg_path_provider: Callable[[], Optional[str]],
        schedule: Callable[[int, Callable[[], None]], object],
        view: DownloadView,
    ):
        self.service_provider = service_provider
        self._service: Optional[MusicDownloader] = None
        self.sessions = sessions
        self.music_root = music_root
        self.ffmpeg_path_provider = ffmpeg_path_provider
        self.schedule = schedule
        self.view = view
        self.active = False

    def download_session(self, key: str) -> None:
        self._start([key])

    def download_all(self) -> None:
        self._start(list(self.sessions))

    def _start(self, keys) -> None:
        if self.active:
            return

        self.active = True
        self.view.on_download_started()
        self.view.on_download_progress("Đang khởi tạo bộ tải...")
        threading.Thread(
            target=self._initialize_and_download,
            args=(keys,),
            daemon=True,
        ).start()

    def _initialize_and_download(self, keys) -> None:
        try:
            if self._service is None:
                self._service = self.service_provider()
            if not self._service.available:
                self.schedule(0, self.view.show_missing_downloader)
                return
            ffmpeg_path = self.ffmpeg_path_provider()
            if not ffmpeg_path:
                self.schedule(0, self.view.show_missing_ffmpeg)
                return
            self._download_sessions(keys, ffmpeg_path)
        except Exception as error:
            self.schedule(0, lambda failure=error: self.view.on_download_failed(failure))
        finally:
            self.schedule(0, self._finish)

    def _download_sessions(self, keys, ffmpeg_path: str) -> None:
        try:
            for key in keys:
                session = self.sessions[key]
                self.schedule(0, lambda item=session: self.view.on_session_started(item))
                progress = lambda text: self.schedule(
                    0,
                    lambda message=text: self.view.on_download_progress(message),
                )
                output_folder = os.path.join(self.music_root, key)
                result = self._service.download_session(
                    session,
                    output_folder,
                    ffmpeg_path,
                    on_track_progress=progress,
                )
                self.schedule(0, self.view.on_library_updated)
                self.schedule(
                    0,
                    lambda session_key=key, download_result=result, show_popup=len(keys) == 1:
                    self.view.on_session_downloaded(
                        session_key,
                        download_result,
                        show_popup,
                    ),
                )

            if len(keys) > 1:
                self.schedule(0, self.view.on_all_sessions_downloaded)
        except Exception as error:
            self.schedule(0, lambda failure=error: self.view.on_download_failed(failure))

    def _finish(self) -> None:
        self.active = False
        self.view.on_download_finished()
