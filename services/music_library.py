import os
from typing import Dict, List, Optional, Protocol, Tuple

from mutagen import File as MutagenFile, MutagenError

from domain import Session, Track, is_track_duration_valid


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


def get_audio_duration(path: str) -> Optional[float]:
    try:
        audio = MutagenFile(path)
        duration = audio.info.length if audio and audio.info else None
        return float(duration) if duration is not None else None
    except (OSError, MutagenError, AttributeError, TypeError, ValueError):
        return None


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
            valid = [
                path
                for path in candidates
                if is_track_duration_valid(
                    get_audio_duration(path),
                    tracks[index],
                    tracks[index].get("fallback_max_dur", tracks[index]["max_dur"]),
                )
            ]
            slots[index] = max(valid or candidates, key=os.path.getmtime)

    for path in unnumbered:
        try:
            index = slots.index(None)
        except ValueError:
            break
        slots[index] = path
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
        return is_track_duration_valid(
            get_audio_duration(path),
            track,
            track.get("fallback_max_dur", track["max_dur"]),
        )

    @staticmethod
    def get_track_duration(path: str) -> Optional[float]:
        return get_audio_duration(path)
