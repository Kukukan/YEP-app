import os
import re
import shutil
import subprocess
import tempfile
import time
import hashlib
from dataclasses import dataclass
from typing import Callable, List, Optional, Protocol, Tuple
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from domain import (
    MAX_SESSION_DURATION_SECONDS,
    Session,
    Track,
    is_track_duration_valid,
    is_track_title_excluded,
    is_track_title_relevant,
    select_video_in_duration_range,
    session_duration_seconds,
    track_relevance_score,
)
from services.music_library import (
    is_manual_override_file,
    is_manual_placed_file,
)
from services.free_music_sources import (
    FreeMusicSourceSearcher,
    MusicCandidate,
)

try:
    import yt_dlp
except Exception:
    yt_dlp = None


_USER_AGENT = "YEP-Music-Controller/1.0"
_DIRECT_DOWNLOAD_HOSTS = (
    "upload.wikimedia.org",
    "commons.wikimedia.org",
    "archive.org",
    "api.jamendo.com",
    "storage.jamendo.com",
    "prod-1.storage.jamendo.com",
    "prod-2.storage.jamendo.com",
)
_PLAYABLE_EXTS = {".mp3"}
_DIRECT_AUDIO_EXTS = {
    ".mp3", ".wav", ".ogg", ".oga", ".flac", ".m4a", ".aiff", ".opus",
}
_DURATION_HINT = re.compile(r"\b\d+(?:\s*-\s*\d+)?\s*minutes?\b", re.IGNORECASE)
_AUDIO_FILTER = (
    # SWR is FFmpeg's default resampling engine. Some bundled Windows builds
    # reject an explicit resampler selection even though the option is listed.
    "aresample=44100:filter_size=64:phase_shift=10:"
    "exact_rational=1,"
    "alimiter=limit=0.891251:attack=5:release=50"
)
_YOUTUBE_SEARCH_TIMEOUT_SECONDS = 8
_DOWNLOAD_SOCKET_TIMEOUT_SECONDS = 12
_DIRECT_DOWNLOAD_TIMEOUT_SECONDS = 15
_FFMPEG_TIMEOUT_SECONDS = 30
_MAX_TRACK_SEARCH_RANGES = 3
_MAX_TRACK_CANDIDATE_ATTEMPTS = 5
_MAX_ADDITIONAL_ROUNDS = 2
_MAX_ADDITIONAL_CANDIDATE_ATTEMPTS = 8


def _normalized_track_identity(value: str) -> str:
    """Normalize downloaded titles so slot prefixes and update suffixes do not hide duplicates."""
    stem = os.path.splitext(os.path.basename(value))[0]
    stem = re.sub(r"^\d+_(?:auto_|relaxed_)?", "", stem, flags=re.IGNORECASE)
    stem = re.sub(r"\s*\[updated-\d+\]\s*$", "", stem, flags=re.IGNORECASE)
    stem = re.sub(r"\s*\[[A-Za-z0-9_-]{6,}\]\s*$", "", stem)
    return " ".join(re.findall(r"[\w]+", stem.casefold(), flags=re.UNICODE))


def _file_digest(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as audio_file:
        for chunk in iter(lambda: audio_file.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _remove_auto_duplicates(folder: str) -> None:
    """Remove duplicate auto downloads while never deleting manually supplied music."""
    seen_titles = set()
    seen_digests = set()
    for filename in sorted(os.listdir(folder), key=str.casefold):
        path = os.path.join(folder, filename)
        if not os.path.isfile(path) or not filename.lower().endswith(".mp3"):
            continue
        prefix, separator, remainder = filename.partition("_")
        if not (separator and prefix.isdigit() and remainder.casefold().startswith("auto_")):
            continue

        identity = _normalized_track_identity(filename)
        try:
            digest = _file_digest(path)
        except OSError:
            continue
        if (identity and identity in seen_titles) or digest in seen_digests:
            os.remove(path)
            attribution_path = path + ".attribution.txt"
            if os.path.exists(attribution_path):
                os.remove(attribution_path)
            continue
        if identity:
            seen_titles.add(identity)
        seen_digests.add(digest)


def _audio_paths(folder: str) -> List[str]:
    paths = []
    for filename in os.listdir(folder):
        if not filename.lower().endswith((".mp3", ".wav")):
            continue
        path = os.path.join(folder, filename)
        if os.path.isfile(path):
            paths.append(path)
    return paths


def _collect_playlist_identities(paths: List[str]) -> Tuple[set, set]:
    titles = set()
    digests = set()
    for path in paths:
        identity = _normalized_track_identity(path)
        if identity:
            titles.add(identity)
        try:
            digests.add(_file_digest(path))
        except OSError:
            pass
    return titles, digests


def _numbered_track_index(path: str, track_count: int) -> Optional[int]:
    prefix, separator, _ = os.path.basename(path).partition("_")
    if not (separator and prefix.isdigit()):
        return None
    index = int(prefix) - 1
    return index if 0 <= index < track_count else None


def _format_minutes(seconds: int) -> str:
    minutes = seconds / 60
    if minutes.is_integer():
        return str(int(minutes))
    return f"{minutes:g}"


def _format_duration_label(seconds: int) -> str:
    minutes, remainder = divmod(seconds, 60)
    if remainder == 0:
        return f"{minutes} phút"
    return f"{minutes} phút {remainder} giây"


def _build_search_ranges(
    minimum_duration: int,
    preferred_maximum: int,
    maximum_duration: int,
) -> List[Tuple[int, int, int]]:
    ranges = [(minimum_duration, preferred_maximum, 5)]
    extension_minimum = preferred_maximum + 1
    while extension_minimum <= maximum_duration:
        extension_maximum = min(extension_minimum + 29, maximum_duration)
        ranges.append((extension_minimum, extension_maximum, 10))
        extension_minimum = extension_maximum + 1
    return ranges


def _build_duration_search_query(
    query: str,
    minimum_duration: int,
    maximum_duration: int,
    is_extension: bool,
) -> str:
    lower_limit = minimum_duration - 1 if is_extension else minimum_duration
    clean_query = _DURATION_HINT.sub("", query).strip()
    # YouTube treats decimal/range duration text as topical search terms.  Live
    # searches such as "2.5-5 minutes" returned unrelated 2.5 content and hid
    # otherwise valid music. Duration is enforced from extractor metadata.
    return clean_query


def _candidate_is_relevant(title: str, query: str, track: Track) -> bool:
    """Accept configured relevance or meaningful words from the actual query."""
    if is_track_title_relevant(title, track):
        return True
    normalized_title = " " + re.sub(r"[^\w]+", " ", title.casefold()).strip() + " "
    query_words = {
        word for word in re.findall(r"[\w]+", query.casefold())
        if len(word) >= 4 and word not in {
            "background", "music", "instrumental", "copyright", "minutes",
        }
    }
    return bool(query_words) and any(f" {word} " in normalized_title for word in query_words)


@dataclass
class DownloadResult:
    successful_tracks: int
    failed_tracks: List[str]
    last_error: str
    errors: List[str]


@dataclass(frozen=True)
class AcceptedDownload:
    path: str
    duration: float
    digest: str
    identity: str


class TrackValidator(Protocol):
    def is_valid_track(self, path: str, track: Track) -> bool: ...
    def get_track_duration(self, path: str) -> Optional[float]: ...


class MusicDownloader(Protocol):
    @property
    def available(self) -> bool: ...
    def download_session(
        self,
        session: Session,
        output_folder: str,
        ffmpeg_path: str,
        on_track_progress: Optional[Callable[[str], None]] = None,
    ) -> DownloadResult: ...


class _CaptureLogger:
    def __init__(self, errors: List[str]):
        self.errors = errors
    def debug(self, message): pass
    def info(self, message): pass
    def warning(self, message):
        if message and "ERROR" in str(message).upper():
            self.errors.append(str(message)[:200])
    def error(self, message):
        if message:
            self.errors.append(str(message)[:300])


def _is_direct_audio_url(url: str) -> bool:
    parsed = urlparse(url)
    if parsed.scheme != "https":
        return False
    host = (parsed.hostname or "").casefold()
    if host.endswith(".archive.org"):
        return True
    return host in _DIRECT_DOWNLOAD_HOSTS


class MusicDownloadService:
    def __init__(self, track_validator: TrackValidator):
        self.track_validator = track_validator
        self.free_music_sources = FreeMusicSourceSearcher()
        self._active_progress = None

    def _progress(self, message: str) -> None:
        if self._active_progress:
            self._active_progress(message)

    def _select_download(
        self,
        downloaded: List[str],
        candidate,
        track: Track,
        query: str,
        minimum_duration: int,
        maximum_duration: int,
        accepted_titles: set,
        accepted_digests: set,
        used_duration: Optional[float] = None,
        allow_query_relevance: bool = True,
    ) -> Tuple[Optional[AcceptedDownload], str]:
        candidate_title = (
            candidate.title if isinstance(candidate, MusicCandidate) else ""
        )
        candidate_identity = (
            _normalized_track_identity(candidate_title)
            if candidate_title
            else ""
        )
        saw_title_match = False
        saw_duration_match = False
        duplicate_error = ""

        for path in downloaded:
            title = candidate_title or os.path.basename(path)
            path_title = os.path.basename(path)
            title_is_relevant = (
                _candidate_is_relevant(title, query, track)
                if allow_query_relevance
                else is_track_title_relevant(title, track)
            )
            if (
                is_track_title_excluded(path_title, track)
                or is_track_title_excluded(title, track)
                or not title_is_relevant
            ):
                continue
            saw_title_match = True

            duration = self.track_validator.get_track_duration(path)
            if (
                duration is None
                or duration < minimum_duration
                or not is_track_duration_valid(duration, track, maximum_duration)
            ):
                continue
            if (
                used_duration is not None
                and used_duration + duration > MAX_SESSION_DURATION_SECONDS
            ):
                continue
            saw_duration_match = True

            try:
                digest = _file_digest(path)
            except OSError:
                continue
            identity = candidate_identity or _normalized_track_identity(path)
            if digest in accepted_digests:
                duplicate_error = "Bỏ qua bài trùng nội dung âm thanh với playlist hiện tại."
                continue
            if identity and identity in accepted_titles:
                duplicate_error = "Bỏ qua bài trùng tiêu đề với playlist hiện tại."
                continue
            return AcceptedDownload(path, duration, digest, identity), ""

        if duplicate_error:
            return None, duplicate_error
        if not downloaded:
            return None, "Tệp âm thanh không được tạo sau khi tải."
        if not saw_title_match:
            return None, "Tiêu đề bài không khớp session hoặc thuộc nội dung bị loại."
        if not saw_duration_match:
            return None, (
                f"Tệp tải về nằm ngoài khoảng "
                f"{minimum_duration}s-{maximum_duration}s"
            )
        return None, "Không còn đủ thời lượng trong giới hạn 30 phút để thêm bài này."

    def _save_download(
        self,
        accepted: AcceptedDownload,
        candidate,
        output_folder: str,
        track_index: int,
    ) -> str:
        filename = self._candidate_filename(accepted.path, candidate)
        requires_attribution = (
            isinstance(candidate, MusicCandidate)
            and candidate.license_name != "Public domain / CC0"
        )
        target = self._unique_target(
            output_folder,
            track_index,
            filename,
            requires_attribution,
        )
        attribution_path = None
        if isinstance(candidate, MusicCandidate):
            attribution_path = accepted.path + ".attribution.txt"
            self._write_attribution_file(attribution_path, candidate)
        try:
            shutil.move(accepted.path, target)
            if attribution_path and os.path.exists(attribution_path):
                shutil.move(attribution_path, target + ".attribution.txt")
        except OSError:
            for partial_path in (target, target + ".attribution.txt"):
                if os.path.exists(partial_path):
                    os.remove(partial_path)
            raise
        return target

    @property
    def available(self) -> bool:
        return True

    @staticmethod
    def _candidate_filename(downloaded_path: str, candidate) -> str:
        filename = os.path.basename(downloaded_path)
        if not isinstance(candidate, MusicCandidate) or not candidate.title:
            return filename

        extension = os.path.splitext(filename)[1] or ".mp3"
        candidate_stem = re.sub(
            r'[<>:"/\\|?*\x00-\x1f]',
            "_",
            candidate.title,
        )
        candidate_stem = os.path.splitext(candidate_stem)[0].strip(" .")
        if not candidate_stem:
            return filename
        return f"{candidate_stem[:180]}{extension}"

    @staticmethod
    def _unique_target(
        output_folder: str,
        track_index: int,
        filename: str,
        requires_attribution: bool,
    ) -> str:
        target = os.path.join(
            output_folder,
            f"{track_index + 1:02d}_auto_{filename}",
        )
        while os.path.exists(target) or (
            requires_attribution
            and os.path.exists(target + ".attribution.txt")
        ):
            stem, extension = os.path.splitext(target)
            target = f"{stem} [updated-{time.time_ns()}]{extension}"
        return target

    def download_session(
        self,
        session: Session,
        output_folder: str,
        ffmpeg_path: Optional[str] = None,
        on_track_progress: Optional[Callable[[str], None]] = None,
    ) -> DownloadResult:
        self._active_progress = on_track_progress
        os.makedirs(output_folder, exist_ok=True)
        _remove_auto_duplicates(output_folder)
        errors: List[str] = []
        failed_tracks = []
        successful_tracks = 0
        last_error = ""
        logger = _CaptureLogger(errors)
        tracks = session["tracks"]
        existing_audio_paths = _audio_paths(output_folder)
        accepted_titles, accepted_digests = _collect_playlist_identities(
            existing_audio_paths
        )
        resolved_durations: List[Optional[float]] = [None] * len(tracks)
        existing_playlist_duration = 0.0
        counted_existing_paths = set()
        numbered_existing = [[] for _ in tracks]
        unnumbered_existing = []
        for path in existing_audio_paths:
            track_index = _numbered_track_index(path, len(tracks))
            if track_index is None:
                unnumbered_existing.append(path)
            else:
                numbered_existing[track_index].append(path)

        for index, track in enumerate(tracks):
            existing = numbered_existing[index]
            valid_existing = [path for path in existing if self.track_validator.is_valid_track(path, track)]
            manual_overrides = [path for path in valid_existing if is_manual_override_file(path)]
            manual_existing = [path for path in valid_existing if is_manual_placed_file(path)]
            valid_existing = manual_overrides or manual_existing or valid_existing
            if not valid_existing:
                for path in unnumbered_existing[:]:
                    if self.track_validator.is_valid_track(path, track):
                        valid_existing = [path]
                        unnumbered_existing.remove(path)
                        break
            if valid_existing:
                path = max(valid_existing, key=os.path.getmtime)
                duration = self.track_validator.get_track_duration(path)
                if duration is None:
                    raise RuntimeError(f"Could not read duration for valid track: {path}")
                resolved_durations[index] = duration
                counted_existing_paths.add(os.path.normcase(os.path.abspath(path)))

        for path in existing_audio_paths:
            normalized_path = os.path.normcase(os.path.abspath(path))
            if normalized_path in counted_existing_paths:
                continue
            track_index = _numbered_track_index(path, len(tracks))
            candidate_tracks = (
                [tracks[track_index]]
                if track_index is not None
                else tracks
            )
            if not any(
                self.track_validator.is_valid_track(path, track)
                for track in candidate_tracks
            ):
                continue
            duration = self.track_validator.get_track_duration(path)
            if duration is not None:
                existing_playlist_duration += duration
                counted_existing_paths.add(normalized_path)

        for index, track in enumerate(tracks):
            prefix = f"{index + 1:02d}_"
            if on_track_progress:
                on_track_progress(f"Đang tìm bài {track['dur']}: {track['title']}...")

            if resolved_durations[index] is not None:
                successful_tracks += 1
                continue

            max_duration = self._max_allowed_duration(
                index,
                tracks,
                resolved_durations,
                existing_playlist_duration,
            )
            if max_duration < track["min_dur"]:
                track_error = "Không còn đủ thời lượng trong giới hạn 30 phút để thêm bài này."
                failed_tracks.append(track["title"])
                last_error = track_error
                if on_track_progress:
                    on_track_progress(f"Không tải được: {track['title']} - {track_error}")
                continue

            temp_folder = tempfile.mkdtemp(prefix=f".download-{index + 1:02d}-", dir=output_folder)
            success = False
            track_error = ""
            try:
                base_max_duration = min(track["max_dur"], max_duration)
                queries = (track["query"], track["title"] + " background music no copyright")
                search_ranges = _build_search_ranges(
                    track["min_dur"],
                    base_max_duration,
                    max_duration,
                )[:_MAX_TRACK_SEARCH_RANGES]

                attempted_urls = set()
                candidate_attempts = 0
                for range_index, (minimum_duration, search_max_duration, search_count) in enumerate(search_ranges):
                    if success:
                        break
                    if range_index > 0 and on_track_progress:
                        on_track_progress(
                            "Không tìm thấy bài phù hợp, mở rộng tới "
                            f"{_format_duration_label(search_max_duration)}..."
                        )
                    
                    for query in queries:
                        if success or candidate_attempts >= _MAX_TRACK_CANDIDATE_ATTEMPTS:
                            break
                        search_query = _build_duration_search_query(
                            query,
                            minimum_duration,
                            search_max_duration,
                            is_extension=range_index > 0,
                        )

                        candidates, search_error = self._search(
                            search_query, track, search_max_duration, search_count,
                            logger, errors, minimum_duration=minimum_duration,
                        )
                        if not candidates:
                            if not track_error:
                                track_error = search_error
                            continue

                        for candidate in candidates:
                            if candidate_attempts >= _MAX_TRACK_CANDIDATE_ATTEMPTS:
                                track_error = (
                                    "Đã đạt giới hạn 5 candidate cho bài này; "
                                    "chuyển sang bài tiếp theo."
                                )
                                break
                            video_url = candidate.url if isinstance(candidate, MusicCandidate) else candidate
                            if video_url in attempted_urls:
                                continue
                            attempted_urls.add(video_url)
                            candidate_attempts += 1
                            candidate_title = candidate.title if isinstance(candidate, MusicCandidate) else ""
                            candidate_identity = _normalized_track_identity(candidate_title) if candidate_title else ""
                            if candidate_identity and candidate_identity in accepted_titles:
                                track_error = "Bỏ qua bài trùng tiêu đề với playlist hiện tại."
                                continue
                            try:
                                source_name = (
                                    candidate.source
                                    if isinstance(candidate, MusicCandidate)
                                    else "nguồn không xác định"
                                )
                                self._progress(
                                    f"Đang tải candidate {candidate_attempts}/"
                                    f"{_MAX_TRACK_CANDIDATE_ATTEMPTS} từ {source_name}: "
                                    f"{(candidate_title or video_url)[:90]}..."
                                )
                                downloaded = self._download(video_url, temp_folder, ffmpeg_path, logger)
                                accepted, validation_error = self._select_download(
                                    downloaded,
                                    candidate,
                                    track,
                                    search_query,
                                    minimum_duration,
                                    search_max_duration,
                                    accepted_titles,
                                    accepted_digests,
                                )
                                if accepted:
                                    self._save_download(
                                        accepted,
                                        candidate,
                                        output_folder,
                                        index,
                                    )
                                    resolved_durations[index] = accepted.duration
                                    accepted_digests.add(accepted.digest)
                                    if accepted.identity:
                                        accepted_titles.add(accepted.identity)
                                    success = True
                                    successful_tracks += 1
                                else:
                                    track_error = validation_error
                            except Exception as error:
                                source_name = (
                                    candidate.source
                                    if isinstance(candidate, MusicCandidate)
                                    else "nguồn không xác định"
                                )
                                track_error = (
                                    f"{source_name} download/conversion: {str(error)[:320]}"
                                )
                                errors.append(track_error)
                            if success:
                                break
            finally:
                shutil.rmtree(temp_folder)

            if not success:
                last_error = track_error
                failed_tracks.append(track["title"])
                if on_track_progress:
                    on_track_progress(f"Không tải được: {track['title']} - {last_error[:80]}")

        configured_minimum_duration = sum(
            track["min_dur"] for track in tracks
        )
        if configured_minimum_duration >= 15 * 60 and not failed_tracks:
            additional_count, additional_error = self._download_additional_options(
                tracks,
                output_folder,
                ffmpeg_path,
                logger,
                errors,
                accepted_titles,
                accepted_digests,
                existing_playlist_duration
                + session_duration_seconds(resolved_durations),
                on_track_progress,
            )
            successful_tracks += additional_count
            if additional_error:
                last_error = additional_error

        self._active_progress = None
        return DownloadResult(successful_tracks=successful_tracks, failed_tracks=failed_tracks, last_error=last_error, errors=errors)

    @staticmethod
    def _max_allowed_duration(
        index,
        tracks,
        resolved_durations,
        additional_existing_duration=0,
    ) -> int:
        used_duration = (
            session_duration_seconds(resolved_durations)
            + additional_existing_duration
        )
        remaining_minimum = sum(
            track["min_dur"] for other_index, (track, duration) in enumerate(zip(tracks, resolved_durations))
            if other_index != index and duration is None
        )
        available = MAX_SESSION_DURATION_SECONDS - used_duration - remaining_minimum
        return min(tracks[index].get("fallback_max_dur", tracks[index]["max_dur"]), available)

    def _download_additional_options(
        self,
        tracks,
        output_folder,
        ffmpeg_path,
        logger,
        errors,
        accepted_titles,
        accepted_digests,
        used_duration,
        on_track_progress,
    ):
        """Fill remaining session time with unique, relevant playlist options."""
        added = 0
        last_error = ""
        attempted_urls = set()

        candidate_attempts = 0
        for round_index in range(_MAX_ADDITIONAL_ROUNDS):
            added_this_round = False
            for index, track in enumerate(tracks):
                remaining = MAX_SESSION_DURATION_SECONDS - used_duration
                if remaining < track["min_dur"]:
                    continue
                maximum = min(
                    track.get("fallback_max_dur", track["max_dur"]),
                    int(remaining),
                )
                if on_track_progress:
                    on_track_progress(
                        f"Đang tìm thêm lựa chọn vòng {round_index + 1}/"
                        f"{_MAX_ADDITIONAL_ROUNDS}: {track['title']} "
                        f"({used_duration / 60:.1f}/30 phút)..."
                    )
                candidates, search_error = self._search(
                    track["query"],
                    track,
                    maximum,
                    20,
                    logger,
                    errors,
                )
                if not candidates:
                    last_error = search_error or last_error
                    continue

                for candidate in candidates:
                    if candidate_attempts >= _MAX_ADDITIONAL_CANDIDATE_ATTEMPTS:
                        last_error = "Đã đạt giới hạn 8 candidate bổ sung."
                        break
                    url = candidate.url if isinstance(candidate, MusicCandidate) else candidate
                    if url in attempted_urls:
                        continue
                    attempted_urls.add(url)
                    candidate_attempts += 1
                    title = candidate.title if isinstance(candidate, MusicCandidate) else ""
                    identity = _normalized_track_identity(title) if title else ""
                    if identity and identity in accepted_titles:
                        continue

                    temp_folder = tempfile.mkdtemp(
                        prefix=f".extra-{index + 1:02d}-",
                        dir=output_folder,
                    )
                    try:
                        source_name = (
                            candidate.source
                            if isinstance(candidate, MusicCandidate)
                            else "nguồn không xác định"
                        )
                        if on_track_progress:
                            on_track_progress(
                                f"Đang tải lựa chọn bổ sung {candidate_attempts}/"
                                f"{_MAX_ADDITIONAL_CANDIDATE_ATTEMPTS} từ "
                                f"{source_name}: {(title or url)[:80]}..."
                            )
                        downloaded = self._download(url, temp_folder, ffmpeg_path, logger)
                        accepted, validation_error = self._select_download(
                            downloaded,
                            candidate,
                            track,
                            track["query"],
                            track["min_dur"],
                            maximum,
                            accepted_titles,
                            accepted_digests,
                            used_duration,
                            allow_query_relevance=False,
                        )
                        if accepted is None:
                            last_error = validation_error or last_error
                            continue

                        self._save_download(
                            accepted,
                            candidate,
                            output_folder,
                            index,
                        )
                        accepted_digests.add(accepted.digest)
                        if accepted.identity:
                            accepted_titles.add(accepted.identity)
                        used_duration += accepted.duration
                        added += 1
                        added_this_round = True
                        break
                    except Exception as error:
                        last_error = (
                            f"{source_name} additional download/conversion: "
                            f"{str(error)[:300]}"
                        )
                        errors.append(last_error)
                    finally:
                        shutil.rmtree(temp_folder, ignore_errors=True)

            if (
                not added_this_round
                or candidate_attempts >= _MAX_ADDITIONAL_CANDIDATE_ATTEMPTS
            ):
                break

        return added, last_error

    def _search(
        self,
        query: str,
        track: Track,
        max_duration: int,
        search_count: int,
        logger: _CaptureLogger,
        errors: List[str],
        minimum_duration: Optional[int] = None,
    ) -> Tuple[List[MusicCandidate], str]:
        candidates: List[MusicCandidate] = []
        search_errors: List[str] = []
        
        if yt_dlp is not None:
            try:
                self._progress(f"Đang tìm trên YouTube: {query[:90]}...")
                options = {
                    "quiet": True, "no_warnings": True, "noprogress": True, "no_color": True,
                    "logger": logger, "ignoreerrors": True, "noplaylist": True,
                    # Flat search metadata is sufficient for title/duration/url and
                    # avoids an eager watch-page extraction for every result.
                    "extract_flat": "in_playlist", "skip_download": True,
                    "socket_timeout": _YOUTUBE_SEARCH_TIMEOUT_SECONDS,
                    "retries": 1,
                    "extractor_retries": 1,
                }
                # Bộ lọc từ khóa rác
                negative_keywords = (
                    " -review -reaction -tutorial -podcast -vlog -gameplay"
                    " -walkthrough -commentary -essay -analysis -unboxing -tech"
                    " -dark -gloomy -somber -melancholy -sad -depressing"
                    " -funeral -ominous -creepy -eerie -sinister -horror"
                )
                clean_query = query + negative_keywords
                
                with yt_dlp.YoutubeDL(options) as downloader:
                    info = downloader.extract_info(f"ytsearch{search_count}:{clean_query}", download=False)
                entries = []
                if info:
                    if "entries" in info and info["entries"]:
                        entries = list(info["entries"])
                    elif "id" in info:
                        entries = [info]
                        
                for entry in entries:
                    # categories is commonly absent in flat search results.  Treat
                    # an explicit non-music category as a weak signal; title and
                    # duration rules remain authoritative.
                    categories = entry.get("categories") or []
                    if categories and "Music" not in categories and not _candidate_is_relevant(
                        str(entry.get("title") or ""), query, track
                    ):
                        continue

                    title = str(entry.get("title") or "")
                    duration = entry.get("duration")
                    minimum = track["min_dur"] if minimum_duration is None else minimum_duration
                    try:
                        duration_ok = minimum <= float(duration) <= max_duration
                    except (TypeError, ValueError):
                        duration_ok = False
                    video_url = entry.get("webpage_url") or entry.get("url")
                    if video_url and "://" not in str(video_url) and len(str(video_url)) == 11:
                        video_url = f"https://www.youtube.com/watch?v={video_url}"
                    if (
                        not duration_ok
                        or not video_url
                        or is_track_title_excluded(title, track)
                        or not _candidate_is_relevant(title, query, track)
                    ):
                        video_url = None
                    if video_url:
                        candidates.append(
                            MusicCandidate(
                                title=title,
                                url=video_url,
                                duration=float(duration),
                                source="YouTube",
                                source_page=str(entry.get("webpage_url") or video_url),
                                license_name="License not verified",
                                license_url="",
                            )
                        )
            except Exception as error:
                last_error = f"YouTube search: {str(error)[:280]}"
                errors.append(last_error)
                search_errors.append(last_error)

        previous_error_count = len(errors)
        try:
            free_candidates = self.free_music_sources.search(
                query,
                track,
                errors,
                on_progress=self._progress,
            )
        except TypeError as error:
            if "on_progress" not in str(error):
                raise
            free_candidates = self.free_music_sources.search(query, track, errors)
        search_errors.extend(errors[previous_error_count:])
        minimum = track["min_dur"] if minimum_duration is None else minimum_duration
        
        for candidate in free_candidates:
            if (
                minimum <= candidate.duration <= max_duration
                and not is_track_title_excluded(candidate.title, track)
                and _candidate_is_relevant(candidate.title, query, track)
            ):
                candidates.append(candidate)

        candidates.sort(
            key=lambda candidate: (
                -track_relevance_score(candidate.title, track),
                (0 if candidate.source in ("Wikimedia Commons", "Internet Archive", "Jamendo") else 1),
            )
        )
        unique_candidates = []
        seen_urls = set()
        for candidate in candidates:
            if candidate.url not in seen_urls:
                seen_urls.add(candidate.url)
                unique_candidates.append(candidate)
                
        if unique_candidates:
            return unique_candidates, ""
        if search_errors:
            return [], "; ".join(search_errors)
        return [], f"Không tìm thấy bài dài {track['min_dur'] // 60}-{max_duration // 60} phút cho query này"

    @staticmethod
    def _write_attribution_file(attribution_path: str, candidate: MusicCandidate) -> None:
        if candidate.license_name == "Public domain / CC0":
            return
        lines = [
            f"Title: {candidate.title}", f"Source: {candidate.source}",
            f"Source page: {candidate.source_page}", f"License: {candidate.license_name}",
            f"License URL: {candidate.license_url}",
        ]
        if candidate.attribution:
            lines.append(f"Attribution: {candidate.attribution}")
        with open(attribution_path, "x", encoding="utf-8") as attribution_file:
            attribution_file.write("\n".join(lines) + "\n")

    def _download(
        self,
        video_url: str,
        temp_folder: str,
        ffmpeg_path: Optional[str],
        logger: _CaptureLogger,
    ) -> List[str]:
        if _is_direct_audio_url(video_url):
            self._progress("Đang tải file âm thanh trực tiếp...")
            return self._download_direct(video_url, temp_folder, ffmpeg_path)
        if yt_dlp is None:
            raise RuntimeError("Cần cài yt-dlp để tải nguồn này: pip install yt-dlp")
        if not ffmpeg_path:
            raise RuntimeError("Cần ffmpeg để tải nguồn này: pip install imageio-ffmpeg")
        self._progress("Đang tải bằng yt-dlp...")
        return self._download_ytdlp(video_url, temp_folder, ffmpeg_path, logger)

    @staticmethod
    def _download_direct(
        url: str,
        temp_folder: str,
        ffmpeg_path: Optional[str],
    ) -> List[str]:
        parsed = urlparse(url)
        ext = os.path.splitext(parsed.path)[1].lower()
        if ext not in _DIRECT_AUDIO_EXTS:
            raise ValueError(
                f"Định dạng âm thanh {ext or 'không rõ'} không được hỗ trợ"
            )
        if not ffmpeg_path:
            raise RuntimeError("Cần ffmpeg để chuẩn hóa âm thanh tải về")

        source_path = os.path.join(temp_folder, f"source{ext}")
        request = Request(url, headers={"User-Agent": _USER_AGENT})
        with urlopen(
            request,
            timeout=_DIRECT_DOWNLOAD_TIMEOUT_SECONDS,
        ) as response, open(source_path, "wb") as output:
            while True:
                chunk = response.read(65536)
                if not chunk:
                    break
                output.write(chunk)

        output_path = os.path.join(temp_folder, "downloaded.mp3")
        result = subprocess.run(
            [
                ffmpeg_path,
                "-hide_banner",
                "-loglevel", "error",
                "-nostdin",
                "-y",
                "-i", source_path,
                "-vn",
                "-map_metadata", "-1",
                "-af", _AUDIO_FILTER,
                "-ac", "2",
                "-ar", "44100",
                "-codec:a", "libmp3lame",
                "-b:a", "192k",
                output_path,
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
            timeout=_FFMPEG_TIMEOUT_SECONDS,
        )
        if result.returncode or not os.path.isfile(output_path):
            error = result.stderr.decode("utf-8", errors="replace").strip()
            raise RuntimeError(error or "Không thể chuẩn hóa file âm thanh")
        return [output_path]

    @staticmethod
    def _download_ytdlp(video_url: str, temp_folder: str, ffmpeg_path: str, logger: _CaptureLogger) -> List[str]:
        options = {
            "format": "bestaudio/best",
            "outtmpl": os.path.join(temp_folder, "%(title)s [%(id)s].%(ext)s"),
            "postprocessors": [{
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": "192",
            }],
            # Chuẩn hóa MP3 44.1 kHz stereo và giới hạn peak để chống clipping.
            "postprocessor_args": {
                "extractaudio": [
                    "-id3v2_version", "0",
                    "-map_metadata", "-1",
                    "-af", _AUDIO_FILTER,
                    "-ac", "2",
                    "-ar", "44100",
                    "-b:a", "192k",
                ],
            },
            "ffmpeg_location": ffmpeg_path,
            "quiet": True, "no_warnings": True, "noprogress": True, "no_color": True,
            "logger": logger, "ignoreerrors": False, "noplaylist": True,
            "retries": 1,
            "fragment_retries": 1,
            "extractor_retries": 1,
            "socket_timeout": _DOWNLOAD_SOCKET_TIMEOUT_SECONDS,
        }
        with yt_dlp.YoutubeDL(options) as downloader:
            downloader.download([video_url])
        result = []
        for filename in os.listdir(temp_folder):
            full_path = os.path.join(temp_folder, filename)
            if not os.path.isfile(full_path):
                continue
            ext = os.path.splitext(filename)[1].lower()
            if ext in _PLAYABLE_EXTS:
                result.append(full_path)
        return result