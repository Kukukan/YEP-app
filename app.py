"""Application entry point."""

import os
import sys
import tkinter as tk
import imageio_ffmpeg

try:
    import truststore
    truststore.inject_into_ssl()
except ImportError:
    pass

os.environ["IMAGEIO_FFMPEG_EXE"] = imageio_ffmpeg.get_ffmpeg_exe()

from config import MUSIC_DIR, VIDEO_DIR, ensure_media_directories
from domain import SESSIONS
from services.audio_service import VlcAudioService
from services.display_service import enable_per_monitor_dpi_awareness
from services.music_download_service import MusicDownloadService
from services.music_library import MusicLibrary
from services.video_library import VideoLibrary
from services.video_renderer import VlcProjectorRenderer
from services.vlc_runtime import shared_vlc_runtime
from ui.main_window import MainWindow


def create_main_window(root: tk.Tk) -> MainWindow:
    ensure_media_directories(SESSIONS.keys())
    music_library = MusicLibrary(MUSIC_DIR)
    vlc_runtime = shared_vlc_runtime()
    return MainWindow(
        root,
        audio_service=VlcAudioService(vlc_runtime),
        music_library=music_library,
        downloader=MusicDownloadService(music_library),
        projector_renderer=VlcProjectorRenderer(root, vlc_runtime),
        video_library=VideoLibrary(VIDEO_DIR),
    )


def main() -> None:
    if len(sys.argv) > 1:
        from tests.runtime_smoke import run
        run(sys.argv[1:])
        return

    enable_per_monitor_dpi_awareness()
    root = tk.Tk()
    create_main_window(root)
    root.mainloop()


if __name__ == "__main__":
    main()