import os
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from domain import SESSIONS
from services.free_music_sources import MusicCandidate
from services.music_download_service import (
    MusicDownloadService,
    _AUDIO_FILTER,
    _MAX_ADDITIONAL_CANDIDATE_ATTEMPTS,
    _MAX_ADDITIONAL_ROUNDS,
    _MAX_TRACK_CANDIDATE_ATTEMPTS,
    _file_digest,
    _build_duration_search_query,
)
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
    def test_production_attempt_limits_are_finite(self):
        self.assertEqual(_MAX_TRACK_CANDIDATE_ATTEMPTS, 5)
        self.assertEqual(_MAX_ADDITIONAL_ROUNDS, 2)
        self.assertEqual(_MAX_ADDITIONAL_CANDIDATE_ATTEMPTS, 8)

    def test_search_progress_identifies_youtube_and_fallback_sources(self):
        track = dict(SESSIONS["khai_mac"]["tracks"][0])
        service = MusicDownloadService(ExistingTrackLibrary())
        progress = []
        service._active_progress = progress.append

        class FailingClient:
            def __init__(self, options):
                pass
            def __enter__(self):
                return self
            def __exit__(self, *args):
                pass
            def extract_info(self, query, download=False):
                raise TimeoutError("youtube timed out")

        def fallback(query, track, errors, on_progress=None):
            on_progress("Đang tìm trên Internet Archive: piano...")
            return []

        errors = []
        with patch(
            "services.music_download_service.yt_dlp",
            SimpleNamespace(YoutubeDL=FailingClient),
        ), patch.object(service.free_music_sources, "search", side_effect=fallback):
            candidates, error = service._search(
                track["query"], track, 300, 5, SimpleNamespace(), errors
            )

        self.assertEqual(candidates, [])
        self.assertIn("YouTube search: youtube timed out", error)
        self.assertTrue(any("YouTube" in item for item in progress))
        self.assertTrue(any("Internet Archive" in item for item in progress))

    def test_additional_options_stop_after_two_empty_rounds(self):
        track = SESSIONS["game1"]["tracks"][0]
        service = MusicDownloadService(ExistingTrackLibrary())
        with tempfile.TemporaryDirectory() as folder, patch.object(
            service,
            "_search",
            return_value=([], "no candidate"),
        ) as search:
            added, error = service._download_additional_options(
                [track], folder, "ffmpeg", SimpleNamespace(), [], set(), set(),
                0, None,
            )

        self.assertEqual(added, 0)
        self.assertEqual(error, "no candidate")
        self.assertEqual(search.call_count, 1)
    def test_search_query_does_not_add_duration_range_terms(self):
        self.assertEqual(
            _build_duration_search_query("cinematic piano elegant", 150, 300, False),
            "cinematic piano elegant",
        )

    def test_search_accepts_query_match_when_configured_relevance_is_absent(self):
        track = dict(SESSIONS["khai_mac"]["tracks"][0])
        entries = [{
            "title": "Elegant Event Opening Theme",
            "duration": 241,
            "webpage_url": "https://example.com/elegant",
            "categories": [],
        }]
        self.assertEqual(
            self._search_with_fake_client(track, entries),
            "https://example.com/elegant",
        )
    def test_audio_filter_resamples_and_prevents_clipping(self):
        self.assertIn("aresample=44100", _AUDIO_FILTER)
        self.assertIn("filter_size=64", _AUDIO_FILTER)
        self.assertNotIn("resampler=swr", _AUDIO_FILTER)
        self.assertNotIn("resampler=soxr", _AUDIO_FILTER)
        self.assertIn("alimiter=limit=0.891251", _AUDIO_FILTER)

    def test_additional_options_fill_budget_without_exceeding_30_minutes(self):
        tracks = SESSIONS["game1"]["tracks"]
        candidates = [
            MusicCandidate(
                title=f"Energetic Quiz Show Option {index}",
                url=f"https://example.com/option-{index}",
                duration=240,
                source="YouTube",
                source_page=f"https://example.com/option-{index}",
                license_name="License not verified",
                license_url="",
            )
            for index in range(20)
        ]

        class DurationLibrary:
            def is_valid_track(self, path, track):
                return True

            def get_track_duration(self, path):
                return 240

        def download(url, temp_folder, ffmpeg_path, logger):
            path = os.path.join(temp_folder, "downloaded.mp3")
            with open(path, "wb") as audio:
                audio.write(url.encode("utf-8"))
            return [path]

        service = MusicDownloadService(DurationLibrary())
        with tempfile.TemporaryDirectory() as folder, patch.object(
            service,
            "_search",
            return_value=(candidates, ""),
        ), patch.object(service, "_download", side_effect=download):
            added, _ = service._download_additional_options(
                tracks,
                folder,
                "ffmpeg",
                SimpleNamespace(),
                [],
                set(),
                set(),
                6 * 240,
                None,
            )
            audio_files = [
                name for name in os.listdir(folder) if name.endswith(".mp3")
            ]

        self.assertEqual(added, 1)
        self.assertEqual(len(audio_files), 1)
        self.assertLessEqual(6 * 240 + added * 240, 1800)

    def test_additional_options_skip_duplicate_title_and_sha256(self):
        track = SESSIONS["game1"]["tracks"][0]
        duplicate_title = MusicCandidate(
            title="Energetic Quiz Show Existing",
            url="https://example.com/title-duplicate",
            duration=180,
            source="YouTube",
            source_page="https://example.com/title-duplicate",
            license_name="License not verified",
            license_url="",
        )
        duplicate_content = MusicCandidate(
            title="Energetic Quiz Show Same Audio",
            url="https://example.com/content-duplicate",
            duration=180,
            source="YouTube",
            source_page="https://example.com/content-duplicate",
            license_name="License not verified",
            license_url="",
        )
        unique = MusicCandidate(
            title="Energetic Quiz Show Unique",
            url="https://example.com/unique",
            duration=180,
            source="YouTube",
            source_page="https://example.com/unique",
            license_name="License not verified",
            license_url="",
        )

        class DurationLibrary:
            def get_track_duration(self, path):
                return 180

        def download(url, temp_folder, ffmpeg_path, logger):
            path = os.path.join(temp_folder, "downloaded.mp3")
            content = b"existing-audio" if "content-duplicate" in url else url.encode("utf-8")
            with open(path, "wb") as audio:
                audio.write(content)
            return [path]

        service = MusicDownloadService(DurationLibrary())
        with tempfile.TemporaryDirectory() as folder:
            existing = os.path.join(folder, "01_auto_Energetic Quiz Show Existing.mp3")
            with open(existing, "wb") as audio:
                audio.write(b"existing-audio")
            with patch.object(
                service,
                "_search",
                return_value=([duplicate_title, duplicate_content, unique], ""),
            ), patch.object(service, "_download", side_effect=download):
                added, _ = service._download_additional_options(
                    [track],
                    folder,
                    "ffmpeg",
                    SimpleNamespace(),
                    [],
                    {"energetic quiz show existing"},
                    {_file_digest(existing)},
                    1620,
                    None,
                )
            audio_files = sorted(
                name for name in os.listdir(folder) if name.endswith(".mp3")
            )

        self.assertEqual(added, 1)
        self.assertEqual(len(audio_files), 2)
        self.assertTrue(any("Unique" in name for name in audio_files))

    def test_second_download_is_idempotent_when_no_new_candidate_exists(self):
        track = SESSIONS["game1"]["tracks"][0]
        candidate = MusicCandidate(
            title="Energetic Quiz Show Existing",
            url="https://example.com/existing",
            duration=180,
            source="YouTube",
            source_page="https://example.com/existing",
            license_name="License not verified",
            license_url="",
        )

        class DurationLibrary:
            def get_track_duration(self, path):
                return 180

        service = MusicDownloadService(DurationLibrary())
        with tempfile.TemporaryDirectory() as folder:
            existing = os.path.join(folder, "01_auto_Energetic Quiz Show Existing.mp3")
            with open(existing, "wb") as audio:
                audio.write(b"existing")
            before = sorted(os.listdir(folder))
            with patch.object(service, "_search", return_value=([candidate], "")), patch.object(
                service,
                "_download",
            ) as download:
                added, _ = service._download_additional_options(
                    [track],
                    folder,
                    "ffmpeg",
                    SimpleNamespace(),
                    [],
                    {"energetic quiz show existing"},
                    {_file_digest(existing)},
                    1620,
                    None,
                )
            after = sorted(os.listdir(folder))

        self.assertEqual(added, 0)
        self.assertEqual(after, before)
        download.assert_not_called()
    def test_skips_duplicate_candidate_title_and_downloads_next_track(self):
        track = {
            "title": "Award Ceremony",
            "dur": "3-5 phút",
            "min_dur": 180,
            "max_dur": 300,
            "fallback_max_dur": 300,
            "exclude_terms": [],
            "relevance_terms": ["award"],
            "query": "award music",
        }
        duplicate = MusicCandidate(
            title="Award Fanfare",
            url="https://example.com/duplicate",
            duration=240,
            source="YouTube",
            source_page="https://example.com/duplicate",
            license_name="License not verified",
            license_url="",
        )
        replacement = MusicCandidate(
            title="Award Orchestra",
            url="https://example.com/replacement",
            duration=240,
            source="YouTube",
            source_page="https://example.com/replacement",
            license_name="License not verified",
            license_url="",
        )

        def download(url, temp_folder, ffmpeg_path, logger):
            path = os.path.join(temp_folder, "downloaded.mp3")
            with open(path, "wb") as audio_file:
                audio_file.write(url.encode("utf-8"))
            return [path]

        with tempfile.TemporaryDirectory() as folder:
            with open(os.path.join(folder, "01_auto_Award Fanfare.mp3"), "wb") as audio_file:
                audio_file.write(b"existing")
            service = MusicDownloadService(DownloadedTrackLibrary())
            service.track_validator.get_track_duration = lambda path: 240
            with patch.object(service, "_search", return_value=([duplicate, replacement], "")), patch.object(
                service, "_download", side_effect=download
            ):
                result = service.download_session({"tracks": [track]}, folder, "ffmpeg")

            filenames = os.listdir(folder)

        self.assertEqual(result.successful_tracks, 1)
        self.assertEqual(result.failed_tracks, [])
        self.assertTrue(any("Award Orchestra" in filename for filename in filenames))
        self.assertEqual(sum("Award Fanfare" in filename for filename in filenames), 1)

    def test_removes_duplicate_auto_files_but_preserves_manual_files(self):
        from services.music_download_service import _remove_auto_duplicates

        with tempfile.TemporaryDirectory() as folder:
            first = os.path.join(folder, "01_auto_Award Fanfare.mp3")
            duplicate = os.path.join(folder, "02_auto_Award Fanfare [updated-123].mp3")
            manual = os.path.join(folder, "03_manual_Award Fanfare.mp3")
            for path in (first, duplicate, manual):
                with open(path, "wb") as audio_file:
                    audio_file.write(b"same audio")

            _remove_auto_duplicates(folder)

            self.assertTrue(os.path.isfile(first))
            self.assertFalse(os.path.exists(duplicate))
            self.assertTrue(os.path.isfile(manual))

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
                (180, 300, 5, "track query"),
                (
                    180,
                    300,
                    5,
                    "Longer track background music no copyright",
                ),
                (301, 330, 10, "track query"),
                (
                    301,
                    330,
                    10,
                    "Longer track background music no copyright",
                ),
                (331, 360, 10, "track query"),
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

        self.assertEqual(search_durations, [])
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
