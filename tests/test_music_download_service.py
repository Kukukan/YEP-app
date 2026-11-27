import os
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from domain import SESSIONS
from services.music_download_service import MusicDownloadService
from services.music_library import MusicLibrary, map_session_files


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
        validator = DownloadedTrackLibrary()
        validator.get_track_duration = lambda path: 350
        service = MusicDownloadService(validator)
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
        events = []

        def search(
            query,
            track,
            max_duration,
            search_count,
            logger,
            errors,
            minimum_duration=None,
            require_relevance=True,
        ):
            search_calls.append(
                (
                    minimum_duration,
                    max_duration,
                    search_count,
                    require_relevance,
                    query,
                )
            )
            events.append(("search", minimum_duration, max_duration))
            if max_duration <= 330:
                return [], "No standard-duration result"
            return ["https://example.com/audio"], ""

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
                result = service.download_session(
                    session,
                    folder,
                    "ffmpeg",
                    on_track_progress=lambda message: events.append(
                        ("progress", message)
                    ),
                )

            self.assertTrue(os.path.isfile(os.path.join(folder, "01_downloaded.mp3")))

        self.assertEqual(result.successful_tracks, 1)
        self.assertEqual(
            search_calls,
            [
                (180, 300, 5, True, "track query 3-5 minutes"),
                (
                    180,
                    300,
                    5,
                    True,
                    "Longer track instrumental no copyright 3-5 minutes",
                ),
                (180, 300, 10, False, "track query 3-5 minutes"),
                (
                    180,
                    300,
                    10,
                    False,
                    "Longer track instrumental no copyright 3-5 minutes",
                ),
                (301, 330, 10, True, "track query 5-5.5 minutes"),
                (
                    301,
                    330,
                    10,
                    True,
                    "Longer track instrumental no copyright 5-5.5 minutes",
                ),
                (301, 330, 15, False, "track query 5-5.5 minutes"),
                (
                    301,
                    330,
                    15,
                    False,
                    "Longer track instrumental no copyright 5-5.5 minutes",
                ),
                (331, 360, 10, True, "track query 5.5-6 minutes"),
            ],
        )
        expansion_events = [
            (index, event[1])
            for index, event in enumerate(events)
            if event[0] == "progress" and "mở rộng tới" in event[1]
        ]
        self.assertEqual(len(expansion_events), 2)
        first_expansion_index, first_expansion_message = expansion_events[0]
        second_expansion_index, second_expansion_message = expansion_events[1]
        self.assertEqual(
            sum(event[0] == "search" for event in events[:first_expansion_index]),
            4,
        )
        self.assertEqual(
            sum(event[0] == "search" for event in events[:second_expansion_index]),
            8,
        )
        self.assertIn("5 phút 30 giây", first_expansion_message)
        self.assertIn("6 phút", second_expansion_message)

    def test_tries_next_matching_result_when_first_download_fails(self):
        track = {
            "title": "Award Ceremony",
            "dur": "3-5 phút",
            "min_dur": 180,
            "max_dur": 300,
            "fallback_max_dur": 360,
            "exclude_terms": ["birthday"],
            "relevance_terms": ["award", "fanfare"],
            "query": "award ceremony orchestral instrumental",
        }
        entries = [
            {
                "title": "Award Fanfare Instrumental",
                "duration": 240,
                "webpage_url": "https://example.com/unavailable",
            },
            {
                "title": "Award Ceremony Orchestra",
                "duration": 240,
                "webpage_url": "https://example.com/available",
            },
        ]
        download_calls = []

        class FakeSearchClient:
            def __init__(self, options):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *args):
                pass

            def extract_info(self, query, download=False):
                return {"entries": entries}

        def download(video_url, temp_folder, ffmpeg_path, logger):
            download_calls.append(video_url)
            if video_url.endswith("unavailable"):
                raise RuntimeError("The first result is no longer available")
            path = os.path.join(temp_folder, "Award Ceremony.mp3")
            with open(path, "wb") as downloaded:
                downloaded.write(b"audio")
            return [path]

        validator = DownloadedTrackLibrary()
        validator.get_track_duration = lambda path: 240
        service = MusicDownloadService(validator)

        with tempfile.TemporaryDirectory() as folder:
            with patch(
                "services.music_download_service.yt_dlp",
                SimpleNamespace(YoutubeDL=FakeSearchClient),
            ), patch.object(
                service,
                "_download",
                side_effect=download,
            ), patch(
                "services.music_download_service.time.sleep",
            ):
                result = service.download_session(
                    {"tracks": [track]},
                    folder,
                    "ffmpeg",
                )

            self.assertTrue(
                os.path.isfile(os.path.join(folder, "01_Award Ceremony.mp3"))
            )

        self.assertEqual(
            download_calls,
            [
                "https://example.com/unavailable",
                "https://example.com/available",
            ],
        )
        self.assertEqual(result.successful_tracks, 1)
        self.assertEqual(result.failed_tracks, [])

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

    def test_uses_manual_override_duration_when_budgeting_session_downloads(self):
        tracks = SESSIONS["game1"]["tracks"]
        search_durations = []

        def duration(path):
            name = os.path.basename(path)
            if name.startswith("01_manual_"):
                return 330
            if name == "01_Quiz old.mp3":
                return 180
            return 300

        def search(query, track, max_duration, *args, **kwargs):
            search_durations.append(max_duration)
            return [], "No suitable result"

        with tempfile.TemporaryDirectory() as folder:
            for name in (
                "01_manual_Selected music.mp3",
                "01_Quiz old.mp3",
                "02_Quiz existing.mp3",
                "03_Quiz existing.mp3",
                "04_Quiz existing.mp3",
                "05_Quiz existing.mp3",
            ):
                with open(os.path.join(folder, name), "wb") as file:
                    file.write(b"audio")
            future = time.time() + 3600
            os.utime(
                os.path.join(folder, "01_Quiz old.mp3"),
                (future, future),
            )

            service = MusicDownloadService(MusicLibrary(folder))
            with patch(
                "services.music_download_service.yt_dlp",
                SimpleNamespace(YoutubeDL=object),
            ), patch(
                "services.music_library.get_audio_duration",
                side_effect=duration,
            ), patch.object(
                service,
                "_search",
                side_effect=search,
            ), patch("services.music_download_service.time.sleep"):
                result = service.download_session({"tracks": tracks}, folder, "ffmpeg")

        self.assertEqual(search_durations, [270, 270, 270, 270])
        self.assertEqual(result.successful_tracks, 5)
        self.assertEqual(result.failed_tracks, [tracks[5]["title"]])

    def test_replaces_existing_track_with_off_topic_title(self):
        track = {
            "title": "Award Ceremony",
            "dur": "3-5 phút",
            "min_dur": 180,
            "max_dur": 300,
            "fallback_max_dur": 360,
            "exclude_terms": ["birthday", "sinh nhật"],
            "query": "award ceremony orchestral instrumental",
        }

        def search(*args, **kwargs):
            return ["https://example.com/award-fanfare"], ""

        def download(video_url, temp_folder, ffmpeg_path, logger):
            path = os.path.join(temp_folder, "Award Fanfare.mp3")
            with open(path, "wb") as downloaded:
                downloaded.write(b"audio")
            return [path]

        with tempfile.TemporaryDirectory() as folder:
            with open(
                os.path.join(folder, "01_Happy Birthday.mp3"),
                "wb",
            ) as existing:
                existing.write(b"wrong audio")
            service = MusicDownloadService(MusicLibrary(folder))
            with patch(
                "services.music_download_service.yt_dlp",
                SimpleNamespace(YoutubeDL=object),
            ), patch(
                "services.music_library.get_audio_duration",
                return_value=240,
            ), patch.object(
                service,
                "_search",
                side_effect=search,
            ), patch.object(
                service,
                "_download",
                side_effect=download,
            ):
                result = service.download_session(
                    {"tracks": [track]},
                    folder,
                    "ffmpeg",
                )
                mapped = map_session_files(folder, [track])

        self.assertEqual(result.successful_tracks, 1)
        self.assertEqual(
            os.path.basename(mapped[0]),
            "01_Award Fanfare.mp3",
        )

    def test_relaxed_search_accepts_nonexcluded_generic_title(self):
        track = SESSIONS["game1"]["tracks"][0]
        entries = [
            {
                "title": "Happy Birthday Quiz Show Challenge",
                "duration": 240,
                "webpage_url": "https://example.com/birthday",
            },
            {
                "title": "Generic Background Music Instrumental",
                "duration": 240,
                "webpage_url": "https://example.com/generic",
            },
        ]
        searches = []

        class FakeSearchClient:
            def __init__(self, options):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *args):
                pass

            def extract_info(self, query, download=False):
                searches.append(query)
                return {"entries": entries}

        def download(video_url, temp_folder, ffmpeg_path, logger):
            path = os.path.join(temp_folder, "Generic Background Music Instrumental.mp3")
            with open(path, "wb") as downloaded:
                downloaded.write(b"audio")
            return [path]

        with tempfile.TemporaryDirectory() as folder:
            service = MusicDownloadService(MusicLibrary(folder))
            with patch(
                "services.music_download_service.yt_dlp",
                SimpleNamespace(YoutubeDL=FakeSearchClient),
            ), patch.object(
                service,
                "_download",
                side_effect=download,
            ), patch(
                "services.music_library.get_audio_duration",
                return_value=240,
            ):
                result = service.download_session(
                    {"tracks": [track]},
                    folder,
                    "ffmpeg",
                )
                mapped = map_session_files(folder, [track])

            self.assertTrue(
                os.path.isfile(
                    os.path.join(
                        folder,
                        "01_relaxed_Generic Background Music Instrumental.mp3",
                    )
                )
            )

        self.assertEqual(result.successful_tracks, 1)
        self.assertEqual(result.failed_tracks, [])
        self.assertEqual(len(searches), 3)
        self.assertTrue(searches[0].startswith("ytsearch5:"))
        self.assertTrue(searches[1].startswith("ytsearch5:"))
        self.assertTrue(searches[2].startswith("ytsearch10:"))
        self.assertEqual(
            os.path.basename(mapped[0]),
            "01_relaxed_Generic Background Music Instrumental.mp3",
        )

    def test_relaxed_search_still_rejects_excluded_genres(self):
        track = SESSIONS["game1"]["tracks"][0]

        def download(video_url, temp_folder, ffmpeg_path, logger):
            path = os.path.join(temp_folder, "Happy Birthday Quiz Show Challenge.mp3")
            with open(path, "wb") as downloaded:
                downloaded.write(b"audio")
            return [path]

        with tempfile.TemporaryDirectory() as folder:
            service = MusicDownloadService(ExistingTrackLibrary())
            with patch(
                "services.music_download_service.yt_dlp",
                SimpleNamespace(YoutubeDL=object),
            ), patch.object(
                service,
                "_search",
                return_value=(["https://example.com/birthday"], ""),
            ), patch.object(
                service,
                "_download",
                side_effect=download,
            ), patch("services.music_download_service.time.sleep"):
                result = service.download_session(
                    {"tracks": [track]},
                    folder,
                    "ffmpeg",
                )

            self.assertEqual(os.listdir(folder), [])

        self.assertEqual(result.successful_tracks, 0)
        self.assertEqual(result.failed_tracks, [track["title"]])
        self.assertIn("thuộc thể loại bị loại", result.last_error)
