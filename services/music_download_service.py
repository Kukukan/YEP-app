import os
import re
import shutil
import tempfile
import time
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

# Host cho phép tải TRỰC TIẾP qua urllib (không qua yt-dlp)
_DIRECT_DOWNLOAD_HOSTS = (
    "upload.wikimedia.org",
    "commons.wikimedia.org",
    "archive.org",
    "api.jamendo.com",
    "storage.jamendo.com",
    "prod-1.storage.jamendo.com",
    "prod-2.storage.jamendo.com",
)

# MCI Windows chỉ phát được mp3/wav → chỉ nhận hai định dạng này
_PLAYABLE_EXTS = {".mp3", ".wav"}

_DURATION_HINT = re.compile(
    r"\b\d+(?:\s*-\s*\d+)?\s*minutes?\b",
    re.IGNORECASE,
)


@dataclass
class DownloadResult:
    successful_tracks: int
    failed_tracks: List[str]
    last_error: str
    errors: List[str]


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

    def debug(self, message):
        pass

    def info(self, message):
        pass

    def warning(self, message):
        if message and "ERROR" in str(message).upper():
            self.errors.append(str(message)[:200])

    def error(self, message):
        if message:
            self.errors.append(str(message)[:300])


def _is_direct_audio_url(url: str) -> bool:
    """URL trực tiếp từ host cho phép — tải bằng urllib, không cần yt-dlp."""
    parsed = urlparse(url)
    if parsed.scheme != "https":
        return False
    host = (parsed.hostname or "").casefold()
    if host.endswith(".archive.org"):
        return True
    return host in _DIRECT_DOWNLOAD_HOSTS


def _candidate_extension(candidate: MusicCandidate) -> str:
    return os.path.splitext(urlparse(candidate.url).path)[1].lower()


def _candidate_is_supported(candidate: MusicCandidate) -> bool:
    """Loại sớm candidate có định dạng MCI không phát được."""
    if not _is_direct_audio_url(candidate.url):
        return True  # YouTube/khác — để yt-dlp xử lý (nếu có)
    return _candidate_extension(candidate) in _PLAYABLE_EXTS


class MusicDownloadService:
    def __init__(self, track_validator: TrackValidator):
        self.track_validator = track_validator
        self.free_music_sources = FreeMusicSourceSearcher()

    @property
    def available(self) -> bool:
        # Luôn khả dụng nhờ Wikimedia/IA; yt-dlp chỉ để mở rộng thêm
        return True

    def download_session(
        self,
        session: Session,
        output_folder: str,
        ffmpeg_path: Optional[str] = None,
        on_track_progress: Optional[Callable[[str], None]] = None,
    ) -> DownloadResult:
        os.makedirs(output_folder, exist_ok=True)
        errors: List[str] = []
        failed_tracks = []
        successful_tracks = 0
        last_error = ""
        logger = _CaptureLogger(errors)
        tracks = session["tracks"]
        resolved_durations: List[Optional[float]] = [None] * len(tracks)
        unnumbered_existing = []
        for filename in os.listdir(output_folder):
            if not filename.lower().endswith((".mp3", ".wav")):
                continue
            number, separator, _ = filename.partition("_")
            if separator and number.isdigit():
                continue
            unnumbered_existing.append(
                os.path.join(output_folder, filename)
            )

        for index, track in enumerate(tracks):
            prefix = f"{index + 1:02d}_"
            existing = [
                os.path.join(output_folder, filename)
                for filename in os.listdir(output_folder)
                if filename.startswith(prefix)
                and filename.lower().endswith((".mp3", ".wav"))
            ]
            valid_existing = [
                path
                for path in existing
                if self.track_validator.is_valid_track(path, track)
            ]
            manual_overrides = [
                path for path in valid_existing if is_manual_override_file(path)
            ]
            manual_existing = [
                path for path in valid_existing if is_manual_placed_file(path)
            ]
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
            )
            if max_duration < track["min_dur"]:
                track_error = (
                    "Không còn đủ thời lượng trong giới hạn 30 phút "
                    "để thêm bài này."
                )
                failed_tracks.append(track["title"])
                last_error = track_error
                if on_track_progress:
                    on_track_progress(f"Không tải được: {track['title']} - {track_error}")
                continue

            temp_folder = tempfile.mkdtemp(
                prefix=f".download-{index + 1:02d}-",
                dir=output_folder,
            )
            success = False
            track_error = ""
            try:
                base_max_duration = min(track["max_dur"], max_duration)
                queries = (
                    track["query"],
                    track["title"] + " background music no copyright",
                )
                search_ranges = [(track["min_dur"], base_max_duration, 5)]
                minimum_extension_duration = base_max_duration + 1
                while minimum_extension_duration <= max_duration:
                    extension_maximum = min(
                        minimum_extension_duration + 29,
                        max_duration,
                    )
                    search_ranges.append(
                        (minimum_extension_duration, extension_maximum, 10)
                    )
                    minimum_extension_duration = extension_maximum + 1

                attempted_urls = set()
                for range_index, (
                    minimum_duration,
                    search_max_duration,
                    search_count,
                ) in enumerate(search_ranges):
                    if success:
                        break
                    if range_index:
                        upper_limit = self._format_duration(search_max_duration)
                        if range_index == 1:
                            message = (
                                "Không tìm thấy bài tải được trong khoảng chuẩn; "
                                f"mở rộng tới {upper_limit}"
                            )
                        else:
                            previous_limit = self._format_duration(
                                minimum_duration - 1
                            )
                            message = (
                                f"Chưa tìm được bài tải được tới {previous_limit}; "
                                f"tiếp tục mở rộng tới {upper_limit}"
                            )
                        if on_track_progress:
                            on_track_progress(f"{message}: {track['title']}")

                    for query in queries:
                        if success:
                            break
                        lower_limit = (
                            minimum_duration
                            if range_index == 0
                            else minimum_duration - 1
                        )
                        lower_minutes = self._format_minutes(lower_limit)
                        upper_minutes = self._format_minutes(search_max_duration)
                        search_query = _DURATION_HINT.sub("", query).strip()
                        search_query += (
                            f" {lower_minutes}-{upper_minutes} minutes"
                        )

                        candidates, search_error = self._search(
                            search_query,
                            track,
                            search_max_duration,
                            search_count,
                            logger,
                            errors,
                            minimum_duration=minimum_duration,
                        )
                        if not candidates:
                            if not track_error:
                                track_error = search_error
                            continue

                        for candidate in candidates:
                            video_url = (
                                candidate.url
                                if isinstance(candidate, MusicCandidate)
                                else candidate
                            )
                            if video_url in attempted_urls:
                                continue
                            attempted_urls.add(video_url)
                            try:
                                downloaded = self._download(
                                    video_url,
                                    temp_folder,
                                    ffmpeg_path,
                                    logger,
                                    candidate=(
                                        candidate
                                        if isinstance(candidate, MusicCandidate)
                                        else None
                                    ),
                                )
                                candidate_title = (
                                    candidate.title
                                    if isinstance(candidate, MusicCandidate)
                                    else ""
                                )
                                title_valid_downloads = [
                                    path
                                    for path in downloaded
                                    if not is_track_title_excluded(
                                        os.path.basename(path),
                                        track,
                                    )
                                    and not is_track_title_excluded(
                                        candidate_title
                                        or os.path.basename(path),
                                        track,
                                    )
                                    and is_track_title_relevant(
                                        candidate_title
                                        or os.path.basename(path),
                                        track,
                                    )
                                ]
                                measured_downloads = [
                                    (
                                        path,
                                        self.track_validator.get_track_duration(
                                            path
                                        ),
                                    )
                                    for path in title_valid_downloads
                                ]
                                valid_downloads = [
                                    (path, duration)
                                    for path, duration in measured_downloads
                                    if duration is not None
                                    and duration >= minimum_duration
                                    and is_track_duration_valid(
                                        duration,
                                        track,
                                        search_max_duration,
                                    )
                                ]
                                if valid_downloads:
                                    downloaded_path, duration = valid_downloads[0]
                                    downloaded_filename = os.path.basename(
                                        downloaded_path
                                    )
                                    filename = downloaded_filename
                                    if (
                                        isinstance(candidate, MusicCandidate)
                                        and candidate.title
                                    ):
                                        extension = (
                                            os.path.splitext(downloaded_filename)[1]
                                            or ".mp3"
                                        )
                                        candidate_stem = re.sub(
                                            r'[<>:"/\\|?*\x00-\x1f]',
                                            "_",
                                            candidate.title,
                                        )
                                        candidate_stem = os.path.splitext(
                                            candidate_stem
                                        )[0].strip(" .")
                                        if candidate_stem:
                                            filename = (
                                                f"{candidate_stem[:180]}{extension}"
                                            )
                                    target = os.path.join(
                                        output_folder,
                                        prefix + "auto_" + filename,
                                    )
                                    requires_attribution = (
                                        isinstance(candidate, MusicCandidate)
                                        and candidate.license_name
                                        != "Public domain / CC0"
                                    )
                                    while os.path.exists(target) or (
                                        requires_attribution
                                        and os.path.exists(
                                            target + ".attribution.txt"
                                        )
                                    ):
                                        stem, extension = os.path.splitext(target)
                                        target = (
                                            f"{stem} [updated-{time.time_ns()}]"
                                            f"{extension}"
                                        )
                                    attribution_temp_path = None
                                    if isinstance(candidate, MusicCandidate):
                                        attribution_temp_path = (
                                            downloaded_path
                                            + ".attribution.txt"
                                        )
                                        self._write_attribution_file(
                                            attribution_temp_path,
                                            candidate,
                                        )
                                    try:
                                        shutil.move(downloaded_path, target)
                                        if attribution_temp_path and os.path.exists(
                                            attribution_temp_path
                                        ):
                                            shutil.move(
                                                attribution_temp_path,
                                                target + ".attribution.txt",
                                            )
                                    except OSError:
                                        for partial_path in (
                                            target,
                                            target + ".attribution.txt",
                                        ):
                                            if os.path.exists(partial_path):
                                                os.remove(partial_path)
                                        raise
                                    resolved_durations[index] = duration
                                    success = True
                                    successful_tracks += 1
                                elif not downloaded:
                                    track_error = (
                                        "Tệp âm thanh không được tạo sau khi tải."
                                    )
                                elif not title_valid_downloads:
                                    track_error = (
                                        "Tiêu đề bài không khớp session hoặc "
                                        "thuộc nội dung bị loại."
                                    )
                                else:
                                    track_error = (
                                        "Tệp tải về nằm ngoài khoảng "
                                        f"{self._format_duration(minimum_duration)}-"
                                        f"{self._format_duration(search_max_duration)}"
                                    )
                            except Exception as error:
                                track_error = str(error)[:400]
                                errors.append(track_error)
                                time.sleep(1)

                            if success:
                                break
            finally:
                shutil.rmtree(temp_folder)

            if not success:
                last_error = track_error
                failed_tracks.append(track["title"])
                if on_track_progress:
                    on_track_progress(f"Không tải được: {track['title']} - {last_error[:80]}")
                time.sleep(0.5)

        return DownloadResult(
            successful_tracks=successful_tracks,
            failed_tracks=failed_tracks,
            last_error=last_error,
            errors=errors,
        )

    @staticmethod
    def _max_allowed_duration(index, tracks, resolved_durations) -> int:
        used_duration = session_duration_seconds(resolved_durations)
        remaining_minimum = sum(
            track["min_dur"]
            for other_index, (track, duration) in enumerate(
                zip(tracks, resolved_durations)
            )
            if other_index != index and duration is None
        )
        available = (
            MAX_SESSION_DURATION_SECONDS - used_duration - remaining_minimum
        )
        return min(
            tracks[index].get(
                "fallback_max_dur",
                tracks[index]["max_dur"],
            ),
            available,
        )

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
                options = {
                    "quiet": True,
                    "no_warnings": True,
                    "noprogress": True,
                    "no_color": True,
                    "logger": logger,
                    "ignoreerrors": True,
                    "noplaylist": True,
                    "extract_flat": False,
                    "skip_download": True,
                    "socket_timeout": 20,
                }
                with yt_dlp.YoutubeDL(options) as downloader:
                    info = downloader.extract_info(
                        f"ytsearch{search_count}:{query}",
                        download=False,
                    )
                entries = []
                if info:
                    if "entries" in info and info["entries"]:
                        entries = list(info["entries"])
                    elif "id" in info:
                        entries = [info]
                for entry in entries:
                    video_url = select_video_in_duration_range(
                        [entry],
                        (
                            track["min_dur"]
                            if minimum_duration is None
                            else minimum_duration
                        ),
                        max_duration,
                        track.get("exclude_terms", []),
                        [],  # bỏ relevance filter — domain.is_track_title_relevant đã True
                    )
                    if video_url:
                        candidates.append(
                            MusicCandidate(
                                title=str(entry.get("title") or ""),
                                url=video_url,
                                duration=float(entry["duration"]),
                                source="YouTube",
                                source_page=str(
                                    entry.get("webpage_url") or video_url
                                ),
                                license_name="License not verified",
                                license_url="",
                            )
                        )
            except Exception as error:
                last_error = str(error)[:300]
                errors.append(last_error)
                search_errors.append(last_error)

        previous_error_count = len(errors)
        free_candidates = self.free_music_sources.search(
            query,
            track,
            errors,
        )
        search_errors.extend(errors[previous_error_count:])
        minimum = (
            track["min_dur"]
            if minimum_duration is None
            else minimum_duration
        )
        for candidate in free_candidates:
            if (
                minimum <= candidate.duration <= max_duration
                and not is_track_title_excluded(candidate.title, track)
                and is_track_title_relevant(candidate.title, track)
                and _candidate_is_supported(candidate)
            ):
                candidates.append(candidate)

        candidates.sort(
            key=lambda candidate: (
                not is_track_title_relevant(candidate.title, track),
                (
                    0
                    if candidate.source in (
                        "Wikimedia Commons",
                        "Internet Archive",
                        "Jamendo",
                    )
                    else 1
                ),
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
        return [], (
            f"Không tìm thấy bài dài {track['min_dur'] // 60}-"
            f"{max_duration // 60} phút cho query này"
        )

    @staticmethod
    def _write_attribution_file(
        attribution_path: str,
        candidate: MusicCandidate,
    ) -> None:
        if candidate.license_name == "Public domain / CC0":
            return
        lines = [
            f"Title: {candidate.title}",
            f"Source: {candidate.source}",
            f"Source page: {candidate.source_page}",
            f"License: {candidate.license_name}",
            f"License URL: {candidate.license_url}",
        ]
        if candidate.attribution:
            lines.append(f"Attribution: {candidate.attribution}")
        with open(attribution_path, "x", encoding="utf-8") as attribution_file:
            attribution_file.write("\n".join(lines) + "\n")

    @staticmethod
    def _format_duration(seconds: int) -> str:
        minutes, remaining_seconds = divmod(seconds, 60)
        if remaining_seconds:
            return f"{minutes} phút {remaining_seconds:02d} giây"
        return f"{minutes} phút"

    @staticmethod
    def _format_minutes(seconds: int) -> str:
        return f"{seconds / 60:.1f}".rstrip("0").rstrip(".")

    def _download(
        self,
        video_url: str,
        temp_folder: str,
        ffmpeg_path: Optional[str],
        logger: _CaptureLogger,
        candidate: Optional[MusicCandidate] = None,
    ) -> List[str]:
        if _is_direct_audio_url(video_url):
            return self._download_direct(video_url, temp_folder, candidate)
        if yt_dlp is None:
            raise RuntimeError(
                "Cần cài yt-dlp để tải nguồn này: pip install yt-dlp"
            )
        if not ffmpeg_path:
            raise RuntimeError(
                "Cần ffmpeg để tải nguồn này: pip install imageio-ffmpeg"
            )
        return self._download_ytdlp(video_url, temp_folder, ffmpeg_path, logger)

    @staticmethod
    def _download_direct(
        url: str,
        temp_folder: str,
        candidate: Optional[MusicCandidate],
    ) -> List[str]:
        parsed = urlparse(url)
        ext = os.path.splitext(parsed.path)[1].lower()
        if ext not in _PLAYABLE_EXTS:
            raise ValueError(
                f"Định dạng {ext or 'không rõ'} không phát được trên Windows MCI "
                f"— chỉ nhận .mp3 và .wav"
            )
        title = candidate.title if candidate else "track"
        stem = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", title).strip(" .") or "track"
        stem = stem[:150]
        filename = f"{stem}{ext}"
        filepath = os.path.join(temp_folder, filename)
        counter = 2
        while os.path.exists(filepath):
            filepath = os.path.join(temp_folder, f"{stem} ({counter}){ext}")
            counter += 1
        request = Request(url, headers={"User-Agent": _USER_AGENT})
        with urlopen(request, timeout=60) as response, open(filepath, "wb") as output:
            while True:
                chunk = response.read(65536)
                if not chunk:
                    break
                output.write(chunk)
        return [filepath]

    @staticmethod
    def _download_ytdlp(
        video_url: str,
        temp_folder: str,
        ffmpeg_path: str,
        logger: _CaptureLogger,
    ) -> List[str]:
        options = {
            "format": "bestaudio/best",
            "outtmpl": os.path.join(temp_folder, "%(title)s [%(id)s].%(ext)s"),
            "postprocessors": [{
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": "192",
            }],
            "ffmpeg_location": ffmpeg_path,
            "quiet": True,
            "no_warnings": True,
            "noprogress": True,
            "no_color": True,
            "logger": logger,
            "ignoreerrors": False,
            "noplaylist": True,
            "retries": 3,
            "fragment_retries": 3,
            "extractor_retries": 2,
            "socket_timeout": 30,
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