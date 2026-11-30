"""Runtime smoke tests used by the build pipeline and packaged executable."""

import os
import subprocess
import tempfile
import time
import tkinter as tk
from typing import List

from app import create_main_window
from config import APP_DATA_DIR, MUSIC_DIR
from services.audio_service import VlcAudioService
from services.music_download_service import MusicDownloadService
from services.music_library import MusicLibrary, get_audio_duration
from services.vlc_runtime import shared_vlc_runtime


def _wait_for(predicate, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.05)
    return False


def _create_audio_probe(ffmpeg):
    with tempfile.NamedTemporaryFile(
        dir=APP_DATA_DIR,
        prefix=".kiểm-tra-âm-thanh-東京-",
        suffix=".mp3",
        delete=False,
    ) as probe:
        path = probe.name
    result = subprocess.run(
        [
            ffmpeg,
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=1000:duration=2",
            "-t",
            "2",
            "-y",
            path,
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=15,
        check=False,
    )
    duration = get_audio_duration(path)
    if (
        result.returncode
        or not os.path.isfile(path)
        or os.path.getsize(path) == 0
        or duration is None
        or not 1.8 <= duration <= 3
    ):
        raise SystemExit("ffmpeg could not encode an MP3")
    return path


def _create_video_probe(ffmpeg):
    with tempfile.NamedTemporaryFile(
        dir=APP_DATA_DIR,
        prefix=".video-self-test-東京-",
        suffix=".mp4",
        delete=False,
    ) as probe:
        path = probe.name
    result = subprocess.run(
        [
            ffmpeg,
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc=size=320x180:rate=30",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:sample_rate=44100",
            "-t",
            "3",
            "-c:v",
            "mpeg4",
            "-c:a",
            "aac",
            "-pix_fmt",
            "yuv420p",
            "-shortest",
            "-y",
            path,
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=20,
        check=False,
    )
    if result.returncode or not os.path.isfile(path) or os.path.getsize(path) == 0:
        raise SystemExit("ffmpeg could not create a video test clip")
    return path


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

    runtime = shared_vlc_runtime()
    if not runtime.available:
        raise SystemExit(f"Bundled libVLC runtime is unavailable: {runtime.error}")

    probe_path = _create_audio_probe(ffmpeg)
    try:
        audio_service = VlcAudioService(runtime)
        if not audio_service.available:
            raise SystemExit("libVLC audio is unavailable")
        audio_service.load(probe_path)
        try:
            if audio_service.get_mode() != "stopped":
                raise SystemExit("libVLC could not open a Unicode-named MP3")
            audio_service.set_volume(0)
            audio_service.play()
            if not _wait_for(lambda: audio_service.get_mode() == "playing"):
                raise SystemExit("libVLC did not enter the playing state")
        finally:
            audio_service.close()
    finally:
        if os.path.exists(probe_path):
            os.remove(probe_path)


def run_ui_test() -> None:
    root = tk.Tk()
    root.withdraw()
    app = None
    try:
        app = create_main_window(root)
        root.update_idletasks()
        if root.geometry().split("+")[0] != "1180x800":
            raise SystemExit("The default UI geometry is not 1180x800")
        if root.minsize() != (1024, 720):
            raise SystemExit("The UI minimum size is not 1024x720")
        required_widgets = (
            "status_label",
            "session_buttons",
            "session_title",
            "track_listbox",
            "video_label",
            "video_listbox",
            "video_import_btn",
            "video_toggle_btn",
            "now_playing",
            "play_btn",
            "volume_label",
            "volume_slider",
            "replace_track_btn",
            "download_progress",
            "download_label",
        )
        missing_widgets = [name for name in required_widgets if not hasattr(app, name)]
        if missing_widgets:
            raise SystemExit(
                "The UI is missing required widgets: " + ", ".join(missing_widgets)
            )
        if len(app.session_buttons) != 6:
            raise SystemExit("The session selector did not initialize six buttons")
        expected_indices = list(range(len(app.local_files[app.current_session])))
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
        if not app.audio_service.available:
            raise SystemExit("The UI did not initialize bundled libVLC audio")
        if not app.projector_renderer.available:
            raise SystemExit("The UI did not initialize bundled libVLC projector")
    finally:
        if app is not None:
            app.close()
        else:
            root.destroy()


def run_video_test() -> None:
    import imageio_ffmpeg

    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    video_path = _create_video_probe(ffmpeg)
    runtime = shared_vlc_runtime()
    player = None
    media = None
    try:
        if not runtime.available:
            raise SystemExit(f"Bundled libVLC runtime is unavailable: {runtime.error}")
        player = runtime.create_player()
        media = runtime.create_media(video_path)
        player.set_media(media)
        player.audio_set_volume(0)
        if player.play() == -1:
            raise SystemExit("libVLC could not start the packaged video probe")
        states = runtime.vlc.State
        if not _wait_for(
            lambda: player.get_state()
            in (states.Opening, states.Buffering, states.Playing, states.Ended),
            timeout=8,
        ):
            raise SystemExit(f"libVLC video state did not advance: {player.get_state()}")
        if player.get_state() == states.Error:
            raise SystemExit("libVLC reported an error while decoding video")
    finally:
        if player is not None:
            player.stop()
            player.set_media(None)
            player.release()
        if media is not None:
            media.release()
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
