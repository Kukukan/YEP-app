import os
import shutil
from typing import Dict, List, Optional, Protocol, Tuple

from mutagen import File as MutagenFile, MutagenError

from domain import (
    MAX_SESSION_DURATION_SECONDS,
    Session,
    Track,
    is_track_duration_valid,
    is_track_title_excluded,
    is_track_title_valid,
    session_duration_seconds,
)


class MusicLibraryPort(Protocol):
    def scan(
        self,
        sessions: Dict[str, Session],
    ) -> Tuple[
        Dict[str, List[Optional[str]]],
        Dict[str, List[Optional[float]]],
    ]: ...

    def is_valid_track(self, path: str, track: Track) -> bool: ...

    def get_track_duration(self, path: str) -> Optional[float]: ...

    def replace_track_file(
        self,
        session_key: str,
        track_index: int,
        source_path: str,
        tracks: List[Track],
    ) -> str: ...


def get_audio_duration(path: str) -> Optional[float]:
    try:
        audio = MutagenFile(path)
        duration = audio.info.length if audio and audio.info else None
        return float(duration) if duration is not None else None
    except (OSError, MutagenError, AttributeError, TypeError, ValueError):
        return None


def is_suitable_track_file(path: str, track: Track) -> bool:
    title = os.path.splitext(os.path.basename(path))[0]
    if is_manual_override_file(path):
        title_valid = True
    elif is_manual_placed_file(path):
        title_valid = not is_track_title_excluded(title, track)
    else:
        title_valid = is_track_title_valid(title, track)
    return title_valid and is_track_duration_valid(
        get_audio_duration(path),
        track,
        track.get("fallback_max_dur", track["max_dur"]),
    )


def is_manual_override_file(path: str) -> bool:
    prefix, separator, remainder = os.path.basename(path).partition("_")
    return bool(
        separator
        and prefix.isdigit()
        and remainder.casefold().startswith("manual_")
    )


def is_auto_download_file(path: str) -> bool:
    prefix, separator, remainder = os.path.basename(path).partition("_")
    return bool(
        separator
        and prefix.isdigit()
        and remainder.casefold().startswith("auto_")
    )


def is_relaxed_search_file(path: str) -> bool:
    prefix, separator, remainder = os.path.basename(path).partition("_")
    return bool(
        separator
        and prefix.isdigit()
        and remainder.casefold().startswith("relaxed_")
    )


def is_manual_placed_file(path: str) -> bool:
    return not (
        is_auto_download_file(path)
        or is_relaxed_search_file(path)
    )


def map_session_files(folder: str, tracks: List[Track]) -> List[Optional[str]]:
    slots: List[Optional[str]] = [None] * len(tracks)
    numbered = [[] for _ in tracks]
    unnumbered = []

    for filename in sorted(os.listdir(folder), key=str.casefold):
        if not filename.lower().endswith((".mp3", ".wav")):
            continue
        path = os.path.join(folder, filename)
        prefix, separator, _ = filename.partition("_")
        if separator and prefix.isdigit():
            index = int(prefix) - 1
            if 0 <= index < len(tracks):
                numbered[index].append(path)
        else:
            unnumbered.append(path)

    for index, candidates in enumerate(numbered):
        if candidates:
            manual_overrides = [
                path
                for path in candidates
                if is_manual_override_file(path)
                and is_suitable_track_file(path, tracks[index])
            ]
            if manual_overrides:
                slots[index] = max(manual_overrides, key=os.path.getmtime)
                continue
            manually_placed = [
                path
                for path in candidates
                if is_manual_placed_file(path)
                and is_suitable_track_file(path, tracks[index])
            ]
            if manually_placed:
                slots[index] = max(manually_placed, key=os.path.getmtime)
                continue
            valid = [
                path
                for path in candidates
                if is_suitable_track_file(path, tracks[index])
            ]
            if valid:
                slots[index] = max(valid, key=os.path.getmtime)

    for path in unnumbered:
        for index, track in enumerate(tracks):
            if slots[index] is None and is_suitable_track_file(path, track):
                slots[index] = path
                break
    return slots


class MusicLibrary:
    def __init__(self, music_root: str):
        self.music_root = music_root

    def scan(
        self,
        sessions: Dict[str, Session],
    ) -> Tuple[
        Dict[str, List[Optional[str]]],
        Dict[str, List[Optional[float]]],
    ]:
        files_by_session: Dict[str, List[Optional[str]]] = {}
        durations_by_session: Dict[str, List[Optional[float]]] = {}
        for key, session in sessions.items():
            folder = os.path.join(self.music_root, key)
            os.makedirs(folder, exist_ok=True)
            files = map_session_files(folder, session["tracks"])
            files_by_session[key] = files
            durations_by_session[key] = [
                get_audio_duration(path) if path else None for path in files
            ]
        return files_by_session, durations_by_session

    def is_valid_track(self, path: str, track: Track) -> bool:
        return is_suitable_track_file(path, track)

    def replace_track_file(
        self,
        session_key: str,
        track_index: int,
        source_path: str,
        tracks: List[Track],
    ) -> str:
        if type(track_index) is not int or not 0 <= track_index < len(tracks):
            raise ValueError("Invalid session track index")
        source_path = os.path.abspath(source_path)
        if not os.path.isfile(source_path):
            raise FileNotFoundError(source_path)
        extension = os.path.splitext(source_path)[1].lower()
        if extension not in (".mp3", ".wav"):
            raise ValueError("Chỉ hỗ trợ file MP3 hoặc WAV.")

        track = tracks[track_index]
        duration = get_audio_duration(source_path)
        if duration is None:
            raise ValueError("Không đọc được thời lượng file nhạc đã chọn.")

        output_folder = os.path.join(self.music_root, session_key)
        os.makedirs(output_folder, exist_ok=True)
        existing_files = map_session_files(output_folder, tracks)
        other_duration = session_duration_seconds(
            get_audio_duration(path) or 0
            for index, path in enumerate(existing_files)
            if index != track_index and path
        )
        maximum_duration = min(
            track.get("fallback_max_dur", track["max_dur"]),
            MAX_SESSION_DURATION_SECONDS - other_duration,
        )
        if maximum_duration < track["min_dur"]:
            raise ValueError(
                "Không còn đủ thời lượng trong giới hạn 30 phút "
                "để thay bài này."
            )
        if not is_track_duration_valid(duration, track, maximum_duration):
            raise ValueError(
                f"File phải dài từ {track['min_dur'] // 60} đến "
                f"{maximum_duration // 60} phút để giữ tổng session "
                "không quá 30 phút."
            )

        source_name = os.path.basename(source_path)
        stem, extension = os.path.splitext(source_name)
        filename = f"{track_index + 1:02d}_manual_{stem[:180]}{extension}"
        destination = os.path.join(output_folder, filename)
        suffix = 2
        while os.path.exists(destination) and os.path.normcase(
            destination
        ) != os.path.normcase(source_path):
            filename = f"{track_index + 1:02d}_manual_{stem[:170]} ({suffix}){extension}"
            destination = os.path.join(output_folder, filename)
            suffix += 1

        if os.path.normcase(destination) == os.path.normcase(source_path):
            return destination
        try:
            shutil.copy2(source_path, destination)
            os.utime(destination, None)
        except OSError:
            if os.path.exists(destination):
                os.remove(destination)
            raise
        return destination

    @staticmethod
    def get_track_duration(path: str) -> Optional[float]:
        return get_audio_duration(path)
