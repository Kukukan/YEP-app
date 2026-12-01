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

_DURATION_NOT_READ = object()


class MusicLibraryPort(Protocol):
    def fingerprint(self) -> Tuple[Tuple[str, int, int], ...]: ...

    def scan(
        self,
        sessions: Dict[str, Session],
    ) -> Tuple[
        Dict[str, List[Optional[str]]],
        Dict[str, List[Optional[float]]],
    ]: ...

    def scan_with_fingerprint(self, sessions): ...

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
        # Mutagen file objects are falsey when they contain no metadata tags.
        # yt-dlp output intentionally strips metadata, so checking `if audio`
        # discarded valid MP3 files even though MPEGInfo held the duration.
        duration = (
            audio.info.length
            if audio is not None and audio.info is not None
            else None
        )
        return float(duration) if duration is not None else None
    except (OSError, MutagenError, AttributeError, TypeError, ValueError):
        return None


def is_suitable_track_file(
    path: str,
    track: Track,
    duration=_DURATION_NOT_READ,
) -> bool:
    title = os.path.splitext(os.path.basename(path))[0]
    if is_manual_override_file(path):
        title_valid = True
    elif is_manual_placed_file(path):
        title_valid = not is_track_title_excluded(title, track)
    else:
        title_valid = is_track_title_valid(title, track)
    if duration is _DURATION_NOT_READ:
        duration = get_audio_duration(path)
    return title_valid and is_track_duration_valid(
        duration,
        track,
        track.get("fallback_max_dur", track["max_dur"]),
    )


def is_manual_override_file(path: str) -> bool:
    return _numbered_file_kind(path) == "manual"


def is_auto_download_file(path: str) -> bool:
    return _numbered_file_kind(path) == "auto"


def is_relaxed_search_file(path: str) -> bool:
    return _numbered_file_kind(path) == "relaxed"


def _numbered_file_kind(path: str) -> Optional[str]:
    prefix, separator, remainder = os.path.basename(path).partition("_")
    if not separator or not prefix.isdigit():
        return None
    kind, kind_separator, _ = remainder.casefold().partition("_")
    return kind if kind_separator else None


def is_manual_placed_file(path: str) -> bool:
    return not (
        is_auto_download_file(path)
        or is_relaxed_search_file(path)
    )


def _session_audio_paths(folder: str) -> List[str]:
    paths = []
    for filename in sorted(os.listdir(folder), key=str.casefold):
        if filename.lower().endswith((".mp3", ".wav")):
            paths.append(os.path.join(folder, filename))
    return paths


def _newest_suitable_path(
    candidates: List[str],
    track: Track,
) -> Optional[str]:
    suitable = [
        path for path in candidates if is_suitable_track_file(path, track)
    ]
    if not suitable:
        return None

    manual_overrides = [
        path for path in suitable if is_manual_override_file(path)
    ]
    if manual_overrides:
        return max(manual_overrides, key=os.path.getmtime)

    manually_placed = [
        path for path in suitable if is_manual_placed_file(path)
    ]
    return max(manually_placed or suitable, key=os.path.getmtime)


def map_session_files(folder: str, tracks: List[Track]) -> List[Optional[str]]:
    slots: List[Optional[str]] = [None] * len(tracks)
    numbered = [[] for _ in tracks]
    unnumbered = []

    for path in _session_audio_paths(folder):
        filename = os.path.basename(path)
        prefix, separator, _ = filename.partition("_")
        if separator and prefix.isdigit():
            index = int(prefix) - 1
            if 0 <= index < len(tracks):
                numbered[index].append(path)
        else:
            unnumbered.append(path)

    for index, candidates in enumerate(numbered):
        slots[index] = _newest_suitable_path(candidates, tracks[index])

    for path in unnumbered:
        for index, track in enumerate(tracks):
            if slots[index] is None and is_suitable_track_file(path, track):
                slots[index] = path
                break
    return slots


def get_file_track_index(
    path: str,
    tracks: List[Track],
    duration=_DURATION_NOT_READ,
) -> Optional[int]:
    """Return the configured track slot represented by a playlist file."""
    filename = os.path.basename(path)
    prefix, separator, _ = filename.partition("_")
    if separator and prefix.isdigit():
        index = int(prefix) - 1
        if 0 <= index < len(tracks):
            return index
        return None
    for index, track in enumerate(tracks):
        if is_suitable_track_file(path, track, duration):
            return index
    return None


def map_session_playlist(
    folder: str,
    tracks: List[Track],
    durations_by_path: Optional[Dict[str, Optional[float]]] = None,
) -> List[str]:
    """Map every valid session file instead of collapsing each slot to one file."""
    playlist = []
    for path in _session_audio_paths(folder):
        duration = get_audio_duration(path)
        track_index = get_file_track_index(path, tracks, duration)
        if track_index is None:
            continue
        if is_suitable_track_file(path, tracks[track_index], duration):
            playlist.append(path)
            if durations_by_path is not None:
                durations_by_path[path] = duration
    return playlist


class MusicLibrary:
    def __init__(self, music_root: str):
        self.music_root = music_root

    def fingerprint(self) -> Tuple[Tuple[str, int, int], ...]:
        """Return cheap metadata for supported files without reading audio tags."""
        os.makedirs(self.music_root, exist_ok=True)
        entries = []
        for root, directories, filenames in os.walk(self.music_root):
            directories.sort(key=str.casefold)
            for filename in sorted(filenames, key=str.casefold):
                if not filename.casefold().endswith((".mp3", ".wav")):
                    continue
                path = os.path.join(root, filename)
                try:
                    stat = os.stat(path)
                except OSError:
                    continue
                if not os.path.isfile(path):
                    continue
                entries.append(
                    (
                        os.path.relpath(path, self.music_root).replace(os.sep, "/"),
                        stat.st_mtime_ns,
                        stat.st_size,
                    )
                )
        return tuple(entries)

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
            durations_by_path: Dict[str, Optional[float]] = {}
            files = map_session_playlist(
                folder,
                session["tracks"],
                durations_by_path,
            )
            files_by_session[key] = files
            durations_by_session[key] = [
                durations_by_path[path] for path in files
            ]
        return files_by_session, durations_by_session

    def scan_with_fingerprint(self, sessions):
        """Scan once, then return the matching bootstrap fingerprint."""
        files, durations = self.scan(sessions)
        return files, durations, self.fingerprint()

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
        durations_by_path: Dict[str, Optional[float]] = {}
        existing_files = map_session_playlist(
            output_folder,
            tracks,
            durations_by_path,
        )
        other_durations = []
        for path in existing_files:
            path_duration = durations_by_path[path]
            if get_file_track_index(path, tracks, path_duration) == track_index:
                continue
            other_durations.append(path_duration or 0)
        other_duration = session_duration_seconds(other_durations)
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
