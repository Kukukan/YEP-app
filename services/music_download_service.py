import os
import re
import shutil
import tempfile
import time
from dataclasses import dataclass
from typing import Callable, List, Optional, Protocol, Tuple

from domain import (
    MAX_SESSION_DURATION_SECONDS,
    Session,
    Track,
    is_track_duration_valid,
    is_track_title_excluded,
    is_track_title_relevant,
    select_video_in_duration_range,
)
from services.music_library import (
    is_manual_override_file,
    is_relaxed_search_file,
)

try:
    import yt_dlp
except Exception:
    yt_dlp = None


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


class MusicDownloadService:
    def __init__(self, track_validator: TrackValidator):
        self.track_validator = track_validator

    @property
    def available(self) -> bool:
        return yt_dlp is not None

    def download_session(
        self,
        session: Session,
        output_folder: str,
        ffmpeg_path: str,
        on_track_progress: Optional[Callable[[str], None]] = None,
    ) -> DownloadResult:
        if not self.available:
            raise RuntimeError("yt-dlp is unavailable")
        if not ffmpeg_path:
            raise RuntimeError("ffmpeg is unavailable")

        os.makedirs(output_folder, exist_ok=True)
        errors: List[str] = []
        failed_tracks = []
        successful_tracks = 0
        last_error = ""
        logger = _CaptureLogger(errors)
        tracks = session["tracks"]
        resolved_durations: List[Optional[float]] = [None] * len(tracks)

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
            manual_existing = [
                path for path in valid_existing if is_manual_override_file(path)
            ]
            if manual_existing:
                valid_existing = manual_existing
            else:
                strict_existing = [
                    path
                    for path in valid_existing
                    if not is_relaxed_search_file(path)
                ]
                if strict_existing:
                    valid_existing = strict_existing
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
                    track["title"] + " instrumental no copyright",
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

                    for require_relevance in (True, False):
                        if success:
                            break
                        if not require_relevance and on_track_progress:
                            on_track_progress(
                                "Chưa tải được bài khớp tiêu đề session; "
                                "thử thêm kết quả không thuộc thể loại bị loại: "
                                f"{track['title']}"
                            )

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
                            effective_search_count = (
                                search_count
                                if require_relevance
                                else search_count + 5
                            )

                            video_urls, search_error = self._search(
                                search_query,
                                track,
                                search_max_duration,
                                effective_search_count,
                                logger,
                                errors,
                                minimum_duration=minimum_duration,
                                require_relevance=require_relevance,
                            )
                            if not video_urls:
                                if not track_error:
                                    track_error = search_error
                                continue

                            for video_url in video_urls:
                                if video_url in attempted_urls:
                                    continue
                                attempted_urls.add(video_url)
                                try:
                                    downloaded = self._download(
                                        video_url,
                                        temp_folder,
                                        ffmpeg_path,
                                        logger,
                                    )
                                    title_valid_downloads = [
                                        path
                                        for path in downloaded
                                        if not is_track_title_excluded(
                                            os.path.basename(path),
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
                                        filename = os.path.basename(downloaded_path)
                                        if not is_track_title_relevant(filename, track):
                                            prefix_to_use = prefix + "relaxed_"
                                        else:
                                            prefix_to_use = prefix
                                        target = os.path.join(
                                            output_folder,
                                            prefix_to_use + filename,
                                        )
                                        if os.path.exists(target):
                                            stem, extension = os.path.splitext(target)
                                            target = (
                                                f"{stem} [updated-{time.time_ns()}]"
                                                f"{extension}"
                                            )
                                        shutil.move(downloaded_path, target)
                                        resolved_durations[index] = duration
                                        success = True
                                        successful_tracks += 1
                                    elif not downloaded:
                                        track_error = (
                                            "Tệp âm thanh không được tạo sau khi tải."
                                        )
                                    elif not title_valid_downloads:
                                        track_error = (
                                            "Tiêu đề bài tải về thuộc thể loại bị loại."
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
        used_duration = sum(duration or 0 for duration in resolved_durations)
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
        require_relevance: bool = True,
    ) -> Tuple[List[str], str]:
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
            video_urls = []
            seen_urls = set()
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
                    (
                        track.get("relevance_terms", [])
                        if require_relevance
                        else []
                    ),
                )
                if video_url and video_url not in seen_urls:
                    seen_urls.add(video_url)
                    video_urls.append(video_url)
            if video_urls:
                return video_urls, ""
            return [], (
                f"Không tìm thấy bài dài {track['min_dur'] // 60}-"
                f"{max_duration // 60} phút cho query này"
            )
        except Exception as error:
            last_error = str(error)[:300]
            errors.append(last_error)
            return [], last_error

    @staticmethod
    def _format_duration(seconds: int) -> str:
        minutes, remaining_seconds = divmod(seconds, 60)
        if remaining_seconds:
            return f"{minutes} phút {remaining_seconds:02d} giây"
        return f"{minutes} phút"

    @staticmethod
    def _format_minutes(seconds: int) -> str:
        return f"{seconds / 60:.1f}".rstrip("0").rstrip(".")

    @staticmethod
    def _download(video_url, temp_folder, ffmpeg_path, logger):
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
        return [
            os.path.join(temp_folder, filename)
            for filename in os.listdir(temp_folder)
            if filename.lower().endswith(".mp3")
        ]
