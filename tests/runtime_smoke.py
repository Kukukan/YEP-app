"""Runtime smoke tests used by the build pipeline and packaged executable."""

import io
import os
import subprocess
import sys
import tempfile
import time
import tkinter as tk
from typing import List

from config import APP_DATA_DIR, MUSIC_DIR
from services.audio_service import MciAudioService
from services.music_download_service import MusicDownloadService
from services.music_library import MusicLibrary, get_audio_duration
from services.video_service import (
    VIDEO_HEIGHT,
    VIDEO_WIDTH,
    read_video_frame,
)
from ui.main_window import MainWindow


def run_audio_and_media_test() -> None:
    library = MusicLibrary(MUSIC_DIR)
    downloader = MusicDownloadService(library)
    if not downloader.available:
        raise SystemExit("Required media dependencies are missing")

    import imageio_ffmpeg

    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    if not ffmpeg or not os.path.isfile(ffmpeg):
        raise SystemExit("Bundled ffmpeg is missing")

    with tempfile.NamedTemporaryFile(
        dir=APP_DATA_DIR,
        prefix=".kiểm-tra-âm-thanh-東京-",
        suffix=".mp3",
        delete=False,
    ) as probe:
        probe_path = probe.name
    try:
        result = subprocess.run(
            [
                ffmpeg,
                "-hide_banner",
                "-loglevel",
                "error",
                "-f",
                "lavfi",
                "-i",
                "sine=frequency=1000:duration=1",
                "-t",
                "1",
                "-y",
                probe_path,
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=15,
            check=False,
        )
        duration = get_audio_duration(probe_path)
        if (
            result.returncode
            or not os.path.isfile(probe_path)
            or os.path.getsize(probe_path) == 0
            or duration is None
            or not 0.9 <= duration <= 2
        ):
            raise SystemExit("ffmpeg could not encode an MP3")
        audio_service = MciAudioService()
        if not audio_service.available:
            raise SystemExit("Windows MCI audio is unavailable")
        audio_service.load(probe_path)
        try:
            if audio_service.get_mode() != "stopped":
                raise SystemExit("MCI could not open a Unicode-named MP3")
            audio_service.set_volume(0)
            audio_service.play()
            time.sleep(0.15)
            if audio_service.get_mode() != "playing":
                raise SystemExit("MCI did not enter the playing state")
        finally:
            audio_service.stop()
    finally:
        if os.path.exists(probe_path):
            os.remove(probe_path)

    video_result = subprocess.run(
        [
            ffmpeg,
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            f"color=c=black:s={VIDEO_WIDTH}x{VIDEO_HEIGHT}:r=1",
            "-frames:v",
            "1",
            "-pix_fmt",
            "rgb24",
            "-f",
            "rawvideo",
            "pipe:1",
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=15,
        check=False,
    )
    if (
        video_result.returncode
        or read_video_frame(io.BytesIO(video_result.stdout)) is None
    ):
        raise SystemExit("ffmpeg could not decode a video frame")


def run_ui_test() -> None:
    root = tk.Tk()
    root.withdraw()
    try:
        MainWindow(root)
        root.update_idletasks()
        image = tk.PhotoImage(data=b"P6\n1 1\n255\n\x00\x00\x00", format="PPM")
        if image.width() != 1 or image.height() != 1:
            raise SystemExit("Tk could not render a PPM frame")
    finally:
        root.destroy()


def run_video_test() -> None:
    import imageio_ffmpeg

    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    with tempfile.NamedTemporaryFile(
        dir=APP_DATA_DIR,
        prefix=".video-self-test-",
        suffix=".mp4",
        delete=False,
    ) as probe:
        video_path = probe.name

    root = None
    try:
        result = subprocess.run(
            [
                ffmpeg,
                "-hide_banner",
                "-loglevel",
                "error",
                "-f",
                "lavfi",
                "-i",
                "testsrc=size=160x90:rate=15",
                "-t",
                "1",
                "-c:v",
                "mpeg4",
                "-pix_fmt",
                "yuv420p",
                "-y",
                video_path,
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=20,
            check=False,
        )
        if result.returncode or os.path.getsize(video_path) == 0:
            raise SystemExit("ffmpeg could not create a video test clip")

        root = tk.Tk()
        root.withdraw()
        app = MainWindow(root)
        app.video_service.ffmpeg_path = ffmpeg
        rendered = {"frame": False}
        app.play_video(video_path)

        def finish() -> None:
            rendered["frame"] = getattr(app.video_label, "image", None) is not None
            app.stop_video()
            root.quit()

        root.after(1500, finish)
        root.mainloop()
        if not rendered["frame"]:
            raise SystemExit("The video playback pipeline did not render a frame")
    finally:
        if root is not None:
            try:
                root.destroy()
            except tk.TclError:
                pass
        if os.path.exists(video_path):
            os.remove(video_path)


def run(arguments: List[str]) -> None:
    if arguments == ["--self-test"]:
        run_audio_and_media_test()
    elif arguments == ["--ui-self-test"]:
        run_ui_test()
    elif arguments == ["--video-self-test"]:
        run_video_test()
    else:
        raise SystemExit(f"Unknown test command: {' '.join(arguments)}")
