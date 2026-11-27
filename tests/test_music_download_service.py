import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from services.music_download_service import MusicDownloadService


class ExistingTrackLibrary:
    def is_valid_track(self, path, track):
        return True

    def get_track_duration(self, path):
        return 240


class DownloadedTrackLibrary:
    def is_valid_track(self, path, track):
        return False

    def get_track_duration(self, path):
        return 330 if os.path.basename(path) == "downloaded.mp3" else None


class MusicDownloadServiceTests(unittest.TestCase):
    def test_keeps_existing_valid_tracks_without_searching(self):
        def unexpected_download_client(*args, **kwargs):
            raise AssertionError("A valid local track should not trigger a download")

        service = MusicDownloadService(ExistingTrackLibrary())
        session = {
            "tracks": [
                {
                    "title": "Existing track",
                    "dur": "3-5 phút",
                    "min_dur": 180,
                    "max_dur": 300,
                    "query": "unused query",
                }
            ]
        }

        with tempfile.TemporaryDirectory() as folder:
            with open(os.path.join(folder, "01_existing.mp3"), "wb") as track_file:
                track_file.write(b"placeholder")
            with patch(
                "services.music_download_service.yt_dlp",
                SimpleNamespace(YoutubeDL=unexpected_download_client),
            ):
                result = service.download_session(session, folder, "ffmpeg")

        self.assertEqual(result.successful_tracks, 1)
        self.assertEqual(result.failed_tracks, [])

    def test_expands_search_duration_when_standard_range_has_no_match(self):
        service = MusicDownloadService(DownloadedTrackLibrary())
        session = {
            "tracks": [
                {
                    "title": "Longer track",
                    "dur": "3-5 phút",
                    "min_dur": 180,
                    "max_dur": 300,
                    "fallback_max_dur": 360,
                    "query": "track query",
                }
            ]
        }
        search_calls = []

        def search(query, track, max_duration, search_count, logger, errors):
            search_calls.append((max_duration, search_count))
            if max_duration == 300:
                return None, "No standard-duration result"
            return "https://example.com/audio", ""

        def download(video_url, temp_folder, ffmpeg_path, logger):
            path = os.path.join(temp_folder, "downloaded.mp3")
            with open(path, "wb") as downloaded:
                downloaded.write(b"audio")
            return [path]

        with tempfile.TemporaryDirectory() as folder:
            with patch(
                "services.music_download_service.yt_dlp",
                SimpleNamespace(YoutubeDL=object),
            ), patch.object(service, "_search", side_effect=search), patch.object(
                service,
                "_download",
                side_effect=download,
            ):
                result = service.download_session(session, folder, "ffmpeg")

            self.assertTrue(os.path.isfile(os.path.join(folder, "01_downloaded.mp3")))

        self.assertEqual(result.successful_tracks, 1)
        self.assertEqual(search_calls[:3], [(300, 5), (300, 5), (360, 10)])

    def test_extended_search_respects_session_duration_budget(self):
        tracks = [
            {
                "min_dur": 180,
                "max_dur": 300,
                "fallback_max_dur": 360,
            }
            for _ in range(6)
        ]

        max_duration = MusicDownloadService._max_allowed_duration(
            4,
            tracks,
            [360, 360, 360, 360, None, None],
        )

        self.assertEqual(max_duration, 180)
