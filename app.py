"""Application entry point."""

import tkinter as tk

from controllers.download_controller import DownloadController, DownloadView
from config import MUSIC_DIR, VIDEO_DIR, ensure_media_directories
from domain import SESSIONS
from services.audio_service import VlcAudioService
from services.display_service import enable_per_monitor_dpi_awareness
from services.media_volume_service import MediaVolumeService
from services.music_library import MusicLibrary, MusicLibraryPort
from services.music_download_service import (
    create_music_download_service,
    get_ffmpeg_path,
)
from services.video_library import VideoLibrary
from services.video_renderer import VlcProjectorRenderer
from services.vlc_runtime import shared_vlc_runtime
from ui.main_window import MainWindow


def _create_download_controller(
    root: tk.Tk,
    music_library: MusicLibraryPort,
    view: DownloadView,
) -> DownloadController:
    return DownloadController(
        service_provider=lambda: create_music_download_service(music_library),
        sessions=SESSIONS,
        music_root=MUSIC_DIR,
        ffmpeg_path_provider=get_ffmpeg_path,
        schedule=root.after,
        view=view,
    )


def create_main_window(root: tk.Tk) -> MainWindow:
    ensure_media_directories(SESSIONS.keys())
    music_library = MusicLibrary(MUSIC_DIR)
    vlc_runtime = shared_vlc_runtime()
    audio_service = VlcAudioService(vlc_runtime)
    projector_renderer = VlcProjectorRenderer(root, vlc_runtime)
    volume_service = MediaVolumeService(
        audio_service,
        projector_renderer,
        music_volume=SESSIONS["khai_mac"]["default_volume"],
    )
    return MainWindow(
        root,
        audio_service=audio_service,
        music_library=music_library,
        projector_renderer=projector_renderer,
        video_library=VideoLibrary(VIDEO_DIR),
        volume_service=volume_service,
        download_controller_factory=lambda view: _create_download_controller(
            root,
            music_library,
            view,
        ),
    )


def main() -> None:
    enable_per_monitor_dpi_awareness()
    root = tk.Tk()
    create_main_window(root)
    root.mainloop()


if __name__ == "__main__":
    main()