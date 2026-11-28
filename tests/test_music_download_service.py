import os
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from domain import SESSIONS
from services.free_music_sources import MusicCandidate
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
    def test_keeps_user_placed_unnumbered_music_without_searching(self):
        track = {
            "title": "Award Ceremony",
            "dur": "3-5 phút",
            "min_dur": 180,
            "max_dur": 300,
            "exclude_terms": ["podcast"],
            "relevance_terms": ["award"],
            "query": "award ceremony background music",
        }

        service = MusicDownloadService(MusicLibrary(""))
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "My own selection.mp3")
            with open(path, "wb") as file:
                file.write(b"audio")
            with patch(
                "services.music_download_service.yt_dlp",
                SimpleNamespace(YoutubeDL=object),
            ), patch(
                "services.music_library.get_audio_duration",
                return_value=240,
            ), patch.object(
                service,
                "_search",
                side_effect=AssertionError("Manual music should not be searched"),
            ):
                result = service.download_session(
                    {"tracks": [track]},
                    folder,
                    "ffmpeg",
                )

        self.assertEqual(result.successful_tracks, 1)
        self.assertEqual(result.failed_tracks, [])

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
        ):
            search_calls.append(
                (
                    minimum_duration,
                    max_duration,
                    search_count,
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

            self.assertTrue(
                os.path.isfile(os.path.join(folder, "01_auto_downloaded.mp3"))
            )

        self.assertEqual(result.successful_tracks, 1)
        self.assertEqual(
            search_calls,
            [
                (180, 300, 5, "track query 3-5 minutes"),
                (
                    180,
                    300,
                    5,
                    "Longer track background music no copyright 3-5 minutes",
                ),
                (301, 330, 10, "track query 5-5.5 minutes"),
                (
                    301,
                    330,
                    10,
                    "Longer track background music no copyright 5-5.5 minutes",
                ),
                (331, 360, 10, "track query 5.5-6 minutes"),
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
            sum(event[0] == "search" for event in events[:first_expansion_index]), 2,
        )
        self.assertEqual(
            sum(event[0] == "search" for event in events[:second_expansion_index]),
            4,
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
            ), patch.object(
                service.free_music_sources,
                "search",
                return_value=[],
            ), patch(
                "services.music_download_service.time.sleep",
            ):
                result = service.download_session(
                    {"tracks": [track]},
                    folder,
                    "ffmpeg",
                )

            self.assertTrue(
                os.path.isfile(
                    os.path.join(folder, "01_auto_Award Ceremony Orchestra.mp3")
                )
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

        self.assertEqual(search_durations, [270, 270])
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
            "01_auto_Award Fanfare.mp3",
        )

    def test_search_allows_lyrics_but_requires_music_and_session_relevance(self):
        track = SESSIONS["game1"]["tracks"][0]
        entries = [
            {
                "title": "Happy Birthday Quiz Show Challenge",
                "duration": 240,
                "webpage_url": "https://example.com/birthday",
            },
            {
                "title": "Quiz Show Podcast Background Music",
                "duration": 240,
                "webpage_url": "https://example.com/podcast",
            },
            {
                "title": "Quiz Challenge Talk Show",
                "duration": 240,
                "webpage_url": "https://example.com/talkshow",
            },
            {
                "title": "Generic Background Music with Lyrics",
                "duration": 240,
                "webpage_url": "https://example.com/generic-lyrics",
            },
            {
                "title": "Energetic Quiz Show Challenge with Lyrics",
                "duration": 240,
                "webpage_url": "https://example.com/quiz-lyrics",
            },
        ]

        class FakeSearchClient:
            def __init__(self, options):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *args):
                pass

            def extract_info(self, query, download=False):
                return {"entries": entries}

        self.assertEqual(
            "https://example.com/quiz-lyrics",
            self._search_with_fake_client(track, entries),
        )

    def _search_with_fake_client(self, track, entries):
        class FakeSearchClient:
            def __init__(self, options):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *args):
                pass

            def extract_info(self, query, download=False):
                return {"entries": entries}

        service = MusicDownloadService(ExistingTrackLibrary())
        with patch(
            "services.music_download_service.yt_dlp",
            SimpleNamespace(YoutubeDL=FakeSearchClient),
        ), patch.object(service.free_music_sources, "search", return_value=[]):
            candidates, error = service._search(
                "quiz show background music",
                track,
                300,
                10,
                SimpleNamespace(),
                [],
            )
        self.assertEqual(error, "")
        self.assertEqual(len(candidates), 1)
        return candidates[0].url

    def test_prefers_licensed_free_source_before_youtube_and_saves_attribution(self):
        track = {
            "title": "Award Fanfare",
            "dur": "3-5 phút",
            "min_dur": 180,
            "max_dur": 300,
            "fallback_max_dur": 360,
            "exclude_terms": ["birthday"],
            "relevance_terms": ["award", "fanfare"],
            "query": "award ceremony fanfare instrumental",
        }
        free_candidate = MusicCandidate(
            title="Award Fanfare Instrumental",
            url="https://archive.org/download/free-award/award.ogg",
            duration=240,
            source="Internet Archive",
            source_page="https://archive.org/details/free-award",
            license_name="CC BY 4.0",
            license_url="https://creativecommons.org/licenses/by/4.0/",
            attribution="Composer",
        )

        class FakeSearchClient:
            def __init__(self, options):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *args):
                pass

            def extract_info(self, query, download=False):
                return {
                    "entries": [
                        {
                            "title": "Award Fanfare YouTube Instrumental",
                            "duration": 240,
                            "webpage_url": "https://youtube.com/watch?v=award123456",
                        }
                    ]
                }

        download_calls = []

        def download(url, temp_folder, ffmpeg_path, logger):
            download_calls.append(url)
            path = os.path.join(temp_folder, "Track From Archive Album.mp3")
            with open(path, "wb") as file:
                file.write(b"audio")
            return [path]

        service = MusicDownloadService(ExistingTrackLibrary())
        with tempfile.TemporaryDirectory() as folder:
            with patch(
                "services.music_download_service.yt_dlp",
                SimpleNamespace(YoutubeDL=FakeSearchClient),
            ), patch.object(
                service.free_music_sources,
                "search",
                return_value=[free_candidate],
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

            audio_path = os.path.join(
                folder,
                "01_auto_Award Fanfare Instrumental.mp3",
            )
            attribution_path = audio_path + ".attribution.txt"
            self.assertTrue(os.path.isfile(audio_path))
            with patch(
                "services.music_library.get_audio_duration",
                return_value=240,
            ):
                mapped = map_session_files(folder, [track])
            with open(attribution_path, encoding="utf-8") as file:
                attribution = file.read()

        self.assertEqual(result.successful_tracks, 1)
        self.assertEqual(os.path.basename(mapped[0]), os.path.basename(audio_path))
        self.assertEqual(
            download_calls,
            ["https://archive.org/download/free-award/award.ogg"],
        )
        self.assertIn("CC BY 4.0", attribution)
        self.assertIn("Composer", attribution)

    def test_free_source_candidates_still_obey_hard_title_exclusions(self):
        track = {
            "title": "Award Fanfare",
            "dur": "3-5 phút",
            "min_dur": 180,
            "max_dur": 300,
            "fallback_max_dur": 360,
            "exclude_terms": ["birthday"],
            "relevance_terms": ["award", "fanfare"],
            "query": "award ceremony fanfare instrumental",
        }
        candidate = MusicCandidate(
            title="Birthday Award Fanfare Instrumental",
            url="https://archive.org/download/birthday-award/audio.ogg",
            duration=240,
            source="Internet Archive",
            source_page="https://archive.org/details/birthday-award",
            license_name="CC BY 4.0",
            license_url="https://creativecommons.org/licenses/by/4.0/",
            attribution="Composer",
        )

        class FakeSearchClient:
            def __init__(self, options):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *args):
                pass

            def extract_info(self, query, download=False):
                return {"entries": []}

        service = MusicDownloadService(ExistingTrackLibrary())
        with patch(
            "services.music_download_service.yt_dlp",
            SimpleNamespace(YoutubeDL=FakeSearchClient),
        ), patch.object(
            service.free_music_sources,
            "search",
            return_value=[candidate],
        ):
            candidates, error = service._search(
                "award ceremony fanfare instrumental",
                track,
                300,
                5,
                SimpleNamespace(),
                [],
            )

        self.assertEqual(candidates, [])
        self.assertIn("Không tìm thấy", error)

    def test_download_rejects_excluded_titles_from_search_results(self):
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
        self.assertIn("không khớp session", result.last_error)
