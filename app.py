"""Application entry point."""

import os
import sys
import tkinter as tk
import imageio_ffmpeg

# Đảm bảo ffmpeg có sẵn cho tiến trình con của yt-dlp
os.environ["IMAGEIO_FFMPEG_EXE"] = imageio_ffmpeg.get_ffmpeg_exe()

from config import MUSIC_DIR, VIDEO_DIR, ensure_media_directories
from domain import SESSIONS
from services.audio_service import MciAudioService
from services.music_download_service import MusicDownloadService
from services.music_library import MusicLibrary
from services.video_library import VideoLibrary
from services.video_service import VideoPlaybackService
from ui.main_window import MainWindow


def create_main_window(root: tk.Tk) -> MainWindow:
    ensure_media_directories(SESSIONS.keys())
    music_library = MusicLibrary(MUSIC_DIR)
    return MainWindow(
        root,
        audio_service=MciAudioService(),
        music_library=music_library,
        downloader=MusicDownloadService(music_library),
        video_service=VideoPlaybackService(),
        video_audio_service=MciAudioService("yepvideo"),
        video_library=VideoLibrary(VIDEO_DIR),
    )


def main() -> None:
    if len(sys.argv) > 1:
        from tests.runtime_smoke import run
        run(sys.argv[1:])
        return

    root = tk.Tk()
    create_main_window(root)
    root.mainloop()


if __name__ == "__main__":
    main()