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
from app import create_main_window
from services.audio_service import MciAudioService
from services.music_download_service import MusicDownloadService
from services.music_library import MusicLibrary, get_audio_duration
from services.video_service import (
    VIDEO_HEIGHT,
    VIDEO_WIDTH,
    read_video_frame,
)
def run_audio_and_media_test() -> None:
    library = MusicLibrary(MUSIC_DIR)
    downloader = MusicDownloadService(library)
    if not downloader.available:
        raise SystemExit("Required media dependencies are missing")

    import yt_dlp

    with yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True}) as ydl:
        for extractor_name in ("YoutubeSearch", "Youtube", "Generic"):
            ydl.get_info_extractor(extractor_name)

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
        app = create_main_window(root)
        root.update_idletasks()
        expected_indices = [
            index
            for index, path in enumerate(app.local_files[app.current_session])
            if path is not None
        ]
        if app.visible_track_indices != expected_indices:
            raise SystemExit("The UI track list does not match downloaded music files")
        if app.track_listbox.size() != len(expected_indices):
            raise SystemExit("The UI displays tracks without downloaded files")
        if app.replace_track_btn.cget("text") != "📂 Thay bằng file nhạc có sẵn":
            raise SystemExit("The local track replacement control did not initialize")
        if app.video_toggle_btn.cget("text") != "▶ Phát Video":
            raise SystemExit("The video play/pause control did not initialize")
        if app.video_import_btn.cget("text") != "📥 Import Video":
            raise SystemExit("The video import control did not initialize")
        if app.video_listbox.size() != len(app.video_playlist):
            raise SystemExit("The video list does not match imported media")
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
                "-f",
                "lavfi",
                "-i",
                "sine=frequency=440:sample_rate=44100",
                "-t",
                "5",
                "-c:v",
                "mpeg4",
                "-c:a",
                "aac",
                "-pix_fmt",
                "yuv420p",
                "-shortest",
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
        app = create_main_window(root)
        app.video_service.ffmpeg_path = ffmpeg
        app.video_audio_service.set_volume(0)
        app._show_projector_window = lambda: None
        rendered = {"frame": False}
        finish_scheduled = {"value": False}
        original_on_frame = app.video_controller.on_frame

        def observe_frame(frame):
            original_on_frame(frame)
            rendered["frame"] = True
            if not finish_scheduled["value"]:
                finish_scheduled["value"] = True
                root.after_idle(finish)

        app.video_controller.on_frame = observe_frame
        app.play_video(video_path)

        def finish() -> None:
            if not root.winfo_exists():
                return
            app.stop_video()
            root.quit()

        root.after(10000, finish)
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
