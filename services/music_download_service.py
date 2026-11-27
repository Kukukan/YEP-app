import os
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
    select_video_in_duration_range,
)

try:
    import yt_dlp
except Exception:
    yt_dlp = None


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
                    track["title"] + " 3-5 minutes no copyright",
                )
                attempts = [
                    (query, base_max_duration, 5)
                    for query in queries
                ]
                if max_duration > base_max_duration:
                    if on_track_progress:
                        on_track_progress(
                            f"Không tìm thấy bài trong khoảng chuẩn; "
                            f"mở rộng tới {max_duration // 60} phút: "
                            f"{track['title']}"
                        )
                    longer_range = (
                        f"{track['min_dur'] // 60}-"
                        f"{max_duration // 60} minutes"
                    )
                    attempts.extend(
                        (
                            query + f" longer {longer_range}",
                            max_duration,
                            10,
                        )
                        for query in queries
                    )

                for query, search_max_duration, search_count in attempts:
                    if success:
                        break
                    video_url, track_error = self._search(
                        query,
                        track,
                        search_max_duration,
                        search_count,
                        logger,
                        errors,
                    )
                    if not video_url:
                        continue

                    try:
                        downloaded = self._download(
                            video_url,
                            temp_folder,
                            ffmpeg_path,
                            logger,
                        )
                        valid_downloads = [
                            path for path in downloaded
                            if is_track_duration_valid(
                                self.track_validator.get_track_duration(path),
                                track,
                                search_max_duration,
                            )
                        ]
                        if valid_downloads:
                            duration = self.track_validator.get_track_duration(
                                valid_downloads[0]
                            )
                            if duration is None:
                                raise RuntimeError(
                                    "Could not read duration of downloaded track"
                                )
                            target = os.path.join(
                                output_folder,
                                prefix + os.path.basename(valid_downloads[0]),
                            )
                            if os.path.exists(target):
                                stem, extension = os.path.splitext(target)
                                target = f"{stem} [updated-{time.time_ns()}]{extension}"
                            shutil.move(valid_downloads[0], target)
                            resolved_durations[index] = duration
                            success = True
                            successful_tracks += 1
                        else:
                            track_error = (
                                "Tệp tải về nằm ngoài khoảng "
                                f"{track['min_dur'] // 60}-"
                                f"{search_max_duration // 60} phút"
                            )
                    except Exception as error:
                        track_error = str(error)[:400]
                        errors.append(track_error)
                        time.sleep(1)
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
    ) -> Tuple[Optional[str], str]:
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
            video_url = select_video_in_duration_range(
                entries,
                track["min_dur"],
                max_duration,
            )
            if video_url:
                return video_url, ""
            return None, (
                f"Không tìm thấy bài dài {track['min_dur'] // 60}-"
                f"{max_duration // 60} phút cho query này"
            )
        except Exception as error:
            last_error = str(error)[:300]
            errors.append(last_error)
            return None, last_error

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
