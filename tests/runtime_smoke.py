"""Runtime smoke tests used by the build pipeline and packaged executable."""

import os
import subprocess
import sys
import tempfile
import time
import tkinter as tk
import wave
from pathlib import Path
from typing import List

from app import create_main_window
from config import APP_DATA_DIR, MUSIC_DIR, VIDEO_DIR
from services.audio_service import VlcAudioService
from services.music_library import MusicLibrary, get_audio_duration
from services.vlc_runtime import shared_vlc_runtime


def _wait_for(predicate, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.05)
    return False


def _wait_for_video_progress(player, states, initial_time, initial_position, timeout=8.0):
    """Wait for real playback progress without assuming a fixed VLC clock cadence."""
    deadline = time.monotonic() + timeout
    last_state = player.get_state()
    last_time = initial_time
    last_position = initial_position
    while time.monotonic() < deadline:
        last_state = player.get_state()
        last_time = player.get_time()
        last_position = player.get_position()
        if last_state == states.Error:
            return False, last_state, last_time, last_position
        if last_state in (states.Stopped, states.Ended):
            progressed = (
                last_time > max(initial_time, -1)
                or last_position > max(initial_position, -1.0)
            )
            return progressed, last_state, last_time, last_position
        if (
            last_state == states.Playing
            and (
                last_time > max(initial_time, -1)
                or last_position > max(initial_position, -1.0)
            )
        ):
            return True, last_state, last_time, last_position
        time.sleep(0.05)
    return False, last_state, last_time, last_position


def _wait_for_audio_metadata(player, states, timeout=3.0):
    """Wait until VLC exposes audio metadata, or establish that no audio exists."""
    deadline = time.monotonic() + timeout
    track_count = player.audio_get_track_count()
    current_track = player.audio_get_track()
    while time.monotonic() < deadline:
        state = player.get_state()
        if state == states.Error:
            break
        track_count = player.audio_get_track_count()
        current_track = player.audio_get_track()
        if track_count <= 1 or current_track >= 0:
            break
        time.sleep(0.05)
    return track_count, current_track


def _create_audio_probe():
    with tempfile.NamedTemporaryFile(
        dir=APP_DATA_DIR,
        prefix=".kiểm-tra-âm-thanh-東京-",
        suffix=".wav",
        delete=False,
    ) as probe:
        path = probe.name
    with wave.open(path, "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(44100)
        audio.writeframes(b"\0\0" * 44100 * 2)
    duration = get_audio_duration(path)
    if (
        not os.path.isfile(path)
        or os.path.getsize(path) == 0
        or duration is None
        or not 1.8 <= duration <= 3
    ):
        raise SystemExit("Could not create the WAV audio probe")
    return path


def _find_video_probe():
    video_dir = Path(VIDEO_DIR)
    candidates = sorted(path for path in video_dir.rglob("*") if path.suffix.casefold() in {".mp4", ".m4v", ".mov"})
    if not candidates:
        raise SystemExit("No local MP4/M4V/MOV video is available for the video self-test")
    return str(candidates[0])


def run_audio_and_media_test() -> None:
    try:
        import truststore
        truststore.inject_into_ssl()
    except ImportError:
        pass
    from services.music_download_service import MusicDownloadService

    library = MusicLibrary(MUSIC_DIR)
    downloader = MusicDownloadService(library)
    if not downloader.available:
        raise SystemExit("Download service is unavailable")

    import certifi
    import imageio_ffmpeg
    import truststore
    import yt_dlp
    from controllers.download_controller import DownloadController
    from services.free_music_sources import FreeMusicSourceSearcher
    from services.jamendo_source import JamendoSearcher
    from yt_dlp.extractor.generic import GenericIE
    from yt_dlp.extractor.youtube import YoutubeIE, YoutubeSearchIE

    required_objects = (
        certifi.where,
        truststore.inject_into_ssl,
        DownloadController,
        FreeMusicSourceSearcher,
        JamendoSearcher,
        GenericIE,
        YoutubeIE,
        YoutubeSearchIE,
        yt_dlp.YoutubeDL,
    )
    if not all(required_objects):
        raise SystemExit("Packaged download dependencies are incomplete")

    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    if not ffmpeg or not os.path.isfile(ffmpeg):
        raise SystemExit("Bundled ffmpeg is missing")

    with tempfile.TemporaryDirectory() as folder:
        source = os.path.join(folder, "probe.wav")
        output = os.path.join(folder, "probe.mp3")
        with wave.open(source, "wb") as audio:
            audio.setnchannels(1)
            audio.setsampwidth(2)
            audio.setframerate(8000)
            audio.writeframes(b"\0\0" * 8000)
        result = subprocess.run(
            [ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y", "-i", source, output],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=20,
            check=False,
        )
        if result.returncode or not os.path.isfile(output) or os.path.getsize(output) == 0:
            raise SystemExit("Bundled ffmpeg could not convert WAV to MP3")
    runtime = shared_vlc_runtime()
    if not runtime.available:
        raise SystemExit(f"Bundled libVLC runtime is unavailable: {runtime.error}")

    probe_path = _create_audio_probe()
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
            "video_preview_host",
            "video_listbox",
            "video_import_btn",
            "video_toggle_btn",
            "video_replay_btn",
            "now_playing",
            "play_btn",
            "playlist_replay_btn",
            "volume_label",
            "volume_slider",
            "replace_track_btn",
            "download_session_btn",
            "download_all_btn",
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
        if app.music_playlist_view.visible_track_indices != expected_indices:
            raise SystemExit("The UI track list does not match downloaded music files")
        if app.track_listbox.size() != len(expected_indices):
            raise SystemExit("The UI displays tracks without downloaded files")
        if app.replace_track_btn.cget("text") != "📂 Thay bằng file nhạc có sẵn":
            raise SystemExit("The local track replacement control did not initialize")
        if app.download_controller is None:
            raise SystemExit("The production UI did not initialize its downloader")
        if "Tải nhạc Session" not in app.download_session_btn.cget("text"):
            raise SystemExit("The session download control did not initialize")
        if "TẤT CẢ" not in app.download_all_btn.cget("text"):
            raise SystemExit("The all-session download control did not initialize")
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
    video_path = _find_video_probe()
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


def run_video_stress_test(cycles=10) -> None:
    video_path = _find_video_probe()
    runtime = shared_vlc_runtime()
    if not runtime.available:
        raise SystemExit(f"Bundled libVLC runtime is unavailable: {runtime.error}")

    states = runtime.vlc.State
    for cycle in range(1, cycles + 1):
        player = None
        media = None
        try:
            player = runtime.create_player()
            media = runtime.create_media(video_path)
            player.set_media(media)
            initial_time = player.get_time()
            initial_position = player.get_position()
            if player.play() == -1:
                raise SystemExit(
                    f"Packaged video stress cycle {cycle}: play returned -1"
                )
            device_result = player.audio_output_device_set(None, None)
            if device_result not in (None, 0):
                raise SystemExit(
                    f"Packaged video stress cycle {cycle}: default output "
                    f"returned {device_result!r}"
                )
            mute_result = player.audio_set_mute(False)
            if mute_result not in (None, 0):
                raise SystemExit(
                    f"Packaged video stress cycle {cycle}: unmute returned "
                    f"{mute_result!r}"
                )
            volume_result = player.audio_set_volume(50)
            if volume_result not in (None, 0):
                raise SystemExit(
                    f"Packaged video stress cycle {cycle}: volume returned "
                    f"{volume_result!r}"
                )
            if not _wait_for(
                lambda: player.get_state()
                in (states.Playing, states.Ended, states.Error),
                timeout=8,
            ):
                raise SystemExit(
                    f"Packaged video stress cycle {cycle}: startup timeout, "
                    f"state={player.get_state()}"
                )
            if player.get_state() == states.Error:
                raise SystemExit(
                    f"Packaged video stress cycle {cycle}: decode error"
                )
            progressed, progress_state, current_time, current_position = (
                _wait_for_video_progress(
                    player,
                    states,
                    initial_time,
                    initial_position,
                    timeout=8,
                )
            )
            if not progressed:
                raise SystemExit(
                    f"Packaged video stress cycle {cycle}: playback did not "
                    f"progress, state={progress_state}, initial_time={initial_time}, "
                    f"time={current_time}, initial_position={initial_position}, "
                    f"position={current_position}"
                )
            track_count, current_track = _wait_for_audio_metadata(
                player,
                states,
            )
            if track_count > 1 and current_track < 0:
                raise SystemExit(
                    f"Packaged video stress cycle {cycle}: audio track unavailable"
                )
            mute_state = player.audio_get_mute()
            if mute_state > 0:
                raise SystemExit(
                    f"Packaged video stress cycle {cycle}: player is muted"
                )
            actual_volume = player.audio_get_volume()
            if actual_volume != 50:
                raise SystemExit(
                    f"Packaged video stress cycle {cycle}: volume is "
                    f"{actual_volume}, expected 50"
                )
            print(
                f"PACKAGED_VIDEO_STRESS cycle={cycle} state={player.get_state()} "
                f"time={player.get_time()} tracks={track_count} "
                f"track={current_track} mute={mute_state} "
                f"volume={actual_volume}"
            )
        finally:
            if player is not None:
                player.stop()
                stopped = _wait_for(
                    lambda: player.get_state()
                    in (states.Stopped, states.Ended, states.Error),
                    timeout=2.0,
                )
                if not stopped:
                    raise SystemExit(
                        f"Packaged video stress cycle {cycle}: stop timeout, "
                        f"state={player.get_state()}"
                    )
                player.set_media(None)
                player.release()
            if media is not None:
                media.release()


def run(arguments: List[str]) -> None:
    if arguments == ["--self-test"]:
        run_audio_and_media_test()
    elif arguments == ["--ui-self-test"]:
        run_ui_test()
    elif arguments == ["--video-self-test"]:
        run_video_test()
    elif arguments == ["--video-stress-self-test"]:
        run_video_stress_test()
    else:
        raise SystemExit(f"Unknown test command: {' '.join(arguments)}")


if __name__ == "__main__":
    run(sys.argv[1:])
