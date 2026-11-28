"""Runtime paths for app data."""

import os
import sys
from typing import Iterable


_AUDIO_EXTENSIONS = {".mp3", ".wav"}
_VIDEO_EXTENSIONS = {
    ".avi",
    ".m4v",
    ".mkv",
    ".mov",
    ".mp4",
    ".mpg",
    ".mpeg",
    ".webm",
    ".wmv",
}
_MEDIA_EXTENSIONS = _AUDIO_EXTENSIONS | _VIDEO_EXTENSIONS


def _contains_media_files(directory: str) -> bool:
    media_directory = os.path.join(directory, "media")
    for root, _, filenames in os.walk(media_directory):
        if any(
            os.path.splitext(filename)[1].casefold() in _MEDIA_EXTENSIONS
            for filename in filenames
        ):
            return True
    return False


def resolve_app_data_dir(
    application_directory: str,
    working_directory: str,
) -> str:
    application_directory = os.path.abspath(application_directory)
    working_directory = os.path.abspath(working_directory)
    if _contains_media_files(application_directory):
        return application_directory
    if (
        working_directory != application_directory
        and _contains_media_files(working_directory)
    ):
        return working_directory
    return application_directory


def get_app_data_dir() -> str:
    if getattr(sys, "frozen", False):
        application_directory = os.path.dirname(os.path.abspath(sys.executable))
    else:
        application_directory = os.path.dirname(os.path.abspath(__file__))
    return resolve_app_data_dir(application_directory, os.getcwd())


APP_DATA_DIR = get_app_data_dir()
MEDIA_DIR = os.path.join(APP_DATA_DIR, "media")
MUSIC_DIR = os.path.join(MEDIA_DIR, "music")
VIDEO_DIR = os.path.join(MEDIA_DIR, "videos")


def ensure_media_directories(session_keys: Iterable[str]) -> None:
    os.makedirs(MEDIA_DIR, exist_ok=True)
    music_directory = os.path.join(MEDIA_DIR, "music")
    os.makedirs(music_directory, exist_ok=True)
    for session_key in session_keys:
        os.makedirs(os.path.join(music_directory, session_key), exist_ok=True)
    os.makedirs(os.path.join(MEDIA_DIR, "videos"), exist_ok=True)
