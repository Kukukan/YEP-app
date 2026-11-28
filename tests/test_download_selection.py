import io
import os
import tempfile
import unittest
from unittest.mock import patch

from domain import (
    SESSIONS,
    is_track_title_valid,
    select_video_in_duration_range,
    should_advance_track,
)
from services.music_library import map_session_files
from services.video_service import (
    VIDEO_FRAME_SIZE,
    VIDEO_HEIGHT,
    VIDEO_WIDTH,
    read_video_frame,
)


class SelectVideoDurationTests(unittest.TestCase):
    def test_selects_first_video_within_duration_range(self):
        entries = [
            {"id": "toosmall001", "duration": 179},
            {"id": "shortvid001", "duration": 180},
            {"id": "shortvid002", "duration": 300},
            {"id": "toolongid01", "duration": 301},
        ]

        self.assertEqual(
            select_video_in_duration_range(entries, 180, 300),
            "https://www.youtube.com/watch?v=shortvid001",
        )

    def test_ignores_unknown_or_out_of_range_durations(self):
        entries = [
            {"id": "unknownvid01"},
            {"id": "shortvideo01", "duration": 120},
            {"id": "longvideo001", "duration": 301},
            None,
        ]

        self.assertIsNone(select_video_in_duration_range(entries, 180, 300))

    def test_keeps_non_youtube_video_url(self):
        entry = {"webpage_url": "https://example.com/video", "duration": 10}

        self.assertEqual(
            select_video_in_duration_range([entry], 5, 30),
            entry["webpage_url"],
        )

    def test_skips_off_topic_result_titles(self):
        entries = [
            {
                "id": "birthday001",
                "title": "Happy Birthday Celebration",
                "duration": 240,
            },
            {
                "id": "awardmusic1",
                "title": "Elegant Award Ceremony Fanfare",
                "duration": 240,
            },
        ]

        self.assertEqual(
            select_video_in_duration_range(
                entries,
                180,
                300,
                ["birthday", "sinh nhật"],
            ),
            "https://www.youtube.com/watch?v=awardmusic1",
        )

    def test_requires_titles_when_relevance_filters_are_enabled(self):
        entry = {
            "id": "untitled001",
            "duration": 240,
        }

        self.assertIsNone(
            select_video_in_duration_range(
                [entry],
                180,
                300,
                ["birthday"],
            )
        )

    def test_requires_session_relevance_and_rejects_bad_genre_titles(self):
        track = SESSIONS["game1"]["tracks"][0]
        entries = [
            {
                "id": "genericmusic01",
                "title": "Generic Royalty Free Background Music",
                "duration": 240,
            },
            {
                "id": "birthdayquiz01",
                "title": "Happy Birthday Quiz Show Challenge",
                "duration": 240,
            },
            {
                "id": "quizmusic01",
                "title": "Energetic Quiz Show Challenge Instrumental",
                "duration": 240,
            },
        ]

        self.assertEqual(
            select_video_in_duration_range(
                entries,
                track["min_dur"],
                track["max_dur"],
                track["exclude_terms"],
                track["relevance_terms"],
            ),
            "https://www.youtube.com/watch?v=quizmusic01",
        )

    def test_generic_titles_do_not_match_a_session_even_without_exclusions(self):
        track = SESSIONS["game1"]["tracks"][0]
        entries = [
            {
                "id": "birthdayquiz01",
                "title": "Happy Birthday Quiz Show Challenge",
                "duration": 240,
            },
            {
                "id": "generic0001",
                "title": "Generic Background Music Instrumental",
                "duration": 240,
            },
        ]

        self.assertIsNone(
            select_video_in_duration_range(
                entries,
                track["min_dur"],
                track["max_dur"],
                track["exclude_terms"],
                track["relevance_terms"],
            ),
        )

    def test_lyrical_music_is_allowed_when_its_title_matches_the_session(self):
        track = SESSIONS["trao_thuong"]["tracks"][0]
        entry = {
            "title": "Award Ceremony Fanfare with Lyrics",
            "duration": 240,
            "webpage_url": "https://example.com/award-lyrics",
        }

        self.assertEqual(
            select_video_in_duration_range(
                [entry],
                track["min_dur"],
                track["max_dur"],
                track["exclude_terms"],
                track["relevance_terms"],
            ),
            "https://example.com/award-lyrics",
        )

    def test_podcast_and_talk_show_results_are_excluded(self):
        track = SESSIONS["game1"]["tracks"][0]
        entries = [
            {
                "id": "quizpodcast01",
                "title": "Quiz Show Podcast Background Music",
                "duration": 240,
            },
            {
                "id": "quiztalkshow1",
                "title": "Quiz Challenge Talk Show",
                "duration": 240,
            },
            {
                "title": "Energetic Quiz Show Challenge",
                "duration": 240,
                "webpage_url": "https://example.com/quiz-music",
            },
        ]

        self.assertEqual(
            select_video_in_duration_range(
                entries,
                track["min_dur"],
                track["max_dur"],
                track["exclude_terms"],
                track["relevance_terms"],
            ),
            "https://example.com/quiz-music",
        )

    def test_permissive_exclusions_allow_relevant_metadata_terms(self):
        track = SESSIONS["khai_mac"]["tracks"][0]
        entries = [
            {
                "id": "welcome0012",
                "title": "Official Music Video - Elegant Welcome Piano Instrumental",
                "duration": 240,
            },
        ]

        self.assertEqual(
            select_video_in_duration_range(
                entries,
                track["min_dur"],
                track["max_dur"],
                track["exclude_terms"],
                track["relevance_terms"],
            ),
            "https://www.youtube.com/watch?v=welcome0012",
        )

    def test_countdown_music_is_not_globally_excluded(self):
        track = SESSIONS["khai_tiec"]["tracks"][0]
        entry = {
            "id": "party012345",
            "title": "YEP Party Countdown Celebration Dance Instrumental",
            "duration": 240,
        }

        self.assertEqual(
            select_video_in_duration_range(
                [entry],
                track["min_dur"],
                track["max_dur"],
                track["exclude_terms"],
                track["relevance_terms"],
            ),
            "https://www.youtube.com/watch?v=party012345",
        )


class ReadVideoFrameTests(unittest.TestCase):
    def test_reads_rgb_frame_and_builds_tk_ppm_data(self):
        frame_data = bytes(VIDEO_FRAME_SIZE)

        self.assertEqual(
            read_video_frame(io.BytesIO(frame_data)),
            f"P6\n{VIDEO_WIDTH} {VIDEO_HEIGHT}\n255\n".encode("ascii")
            + frame_data,
        )

    def test_discards_incomplete_frame(self):
        self.assertIsNone(read_video_frame(io.BytesIO(b"\x00" * 100)))


class SessionPlaylistTests(unittest.TestCase):
    def test_each_session_playlist_targets_15_to_30_minutes(self):
        for session in SESSIONS.values():
            tracks = session["tracks"]
            minimum = sum(track["min_dur"] for track in tracks)
            maximum = sum(track["max_dur"] for track in tracks)
            self.assertGreaterEqual(minimum, 15 * 60)
            self.assertLessEqual(maximum, 30 * 60)

    def test_numbered_files_keep_their_track_slots(self):
        with tempfile.TemporaryDirectory() as folder:
            names = ["01_first.mp3", "03_third.mp3"]
            for name in names:
                open(os.path.join(folder, name), "wb").close()

            tracks = [{"min_dur": 180, "max_dur": 300} for _ in range(4)]
            with patch(
                "services.music_library.get_audio_duration",
                return_value=240,
            ):
                slots = map_session_files(folder, tracks)

            self.assertEqual(os.path.basename(slots[0]), "01_first.mp3")
            self.assertIsNone(slots[1])
            self.assertEqual(os.path.basename(slots[2]), "03_third.mp3")
            self.assertIsNone(slots[3])

    def test_unmatched_files_fill_only_open_slots(self):
        with tempfile.TemporaryDirectory() as folder:
            for name in ("01_first.mp3", "loose.mp3"):
                open(os.path.join(folder, name), "wb").close()

            tracks = [{"min_dur": 180, "max_dur": 300} for _ in range(3)]
            with patch(
                "services.music_library.get_audio_duration",
                return_value=240,
            ):
                slots = map_session_files(folder, tracks)

            self.assertEqual(os.path.basename(slots[0]), "01_first.mp3")
            self.assertEqual(os.path.basename(slots[1]), "loose.mp3")
            self.assertIsNone(slots[2])

    def test_only_duration_valid_tracks_are_mapped(self):
        with tempfile.TemporaryDirectory() as folder:
            names = [
                "01_too_long.mp3",
                "02_extended_track.mp3",
                "not_long_enough.mp3",
            ]
            for name in names:
                open(os.path.join(folder, name), "wb").close()

            durations = {
                "01_too_long.mp3": 400,
                "02_extended_track.mp3": 330,
                "not_long_enough.mp3": 120,
            }
            tracks = [
                {
                    "min_dur": 180,
                    "max_dur": 300,
                    "fallback_max_dur": 360,
                }
                for _ in range(3)
            ]
            with patch(
                "services.music_library.get_audio_duration",
                side_effect=lambda path: durations[os.path.basename(path)],
            ):
                slots = map_session_files(folder, tracks)

            self.assertIsNone(slots[0])
            self.assertEqual(os.path.basename(slots[1]), "02_extended_track.mp3")
            self.assertIsNone(slots[2])

    def test_off_topic_local_tracks_are_not_mapped(self):
        with tempfile.TemporaryDirectory() as folder:
            for name in ("01_Happy Birthday.mp3", "02_Award Fanfare.mp3"):
                open(os.path.join(folder, name), "wb").close()

            tracks = [
                {
                    "min_dur": 180,
                    "max_dur": 300,
                    "fallback_max_dur": 360,
                    "exclude_terms": ["birthday", "sinh nhật"],
                }
                for _ in range(2)
            ]
            with patch(
                "services.music_library.get_audio_duration",
                return_value=240,
            ):
                slots = map_session_files(folder, tracks)

            self.assertIsNone(slots[0])
            self.assertEqual(os.path.basename(slots[1]), "02_Award Fanfare.mp3")

    def test_generic_local_audio_is_hidden_when_it_does_not_match_session(self):
        tracks = SESSIONS["trao_thuong"]["tracks"][:2]
        with tempfile.TemporaryDirectory() as folder:
            for name in (
                "01_auto_Generic Royalty Free Background Music.mp3",
                "02_auto_Award Ceremony Orchestral Fanfare.mp3",
            ):
                open(os.path.join(folder, name), "wb").close()

            with patch(
                "services.music_library.get_audio_duration",
                return_value=240,
            ):
                slots = map_session_files(folder, tracks)

        self.assertIsNone(slots[0])
        self.assertEqual(
            os.path.basename(slots[1]),
            "02_auto_Award Ceremony Orchestral Fanfare.mp3",
        )

    def test_user_placed_music_is_mapped_by_its_session_folder(self):
        track = SESSIONS["trao_thuong"]["tracks"][0]
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "My chosen song.mp3")
            open(path, "wb").close()

            with patch(
                "services.music_library.get_audio_duration",
                return_value=240,
            ):
                slots = map_session_files(folder, [track])

        self.assertEqual(slots[0], path)

    def test_legacy_relaxed_file_cannot_bypass_session_matching(self):
        track = SESSIONS["trao_thuong"]["tracks"][0]
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "01_relaxed_Generic Instrumental.mp3")
            open(path, "wb").close()
            with patch(
                "services.music_library.get_audio_duration",
                return_value=240,
            ):
                slots = map_session_files(folder, [track])

        self.assertIsNone(slots[0])

    def test_each_session_requires_matching_title_and_rejects_bad_styles(self):
        examples = {
            "khai_mac": (
                "Elegant Corporate Opening Piano Instrumental",
                "EDM Opening Party Track",
            ),
            "trao_thuong": (
                "Award Ceremony Orchestral Fanfare",
                "Techno Award Club Mix",
            ),
            "game1": (
                "Energetic Quiz Show Challenge",
                "Relaxing Piano Meditation",
            ),
            "game2": (
                "Team Party Funk Groove",
                "Romantic Wedding Love Song",
            ),
            "quay_thuong": (
                "Lucky Draw Suspense Reveal",
                "Funny Comedy Prize Prank",
            ),
            "khai_tiec": (
                "YEP Celebration Dance Groove",
                "Sad Meditation Sleep Music",
            ),
        }

        for session_key, (relevant_title, excluded_title) in examples.items():
            with self.subTest(session=session_key):
                track = SESSIONS[session_key]["tracks"][0]
                self.assertTrue(is_track_title_valid(relevant_title, track))
                self.assertFalse(is_track_title_valid(excluded_title, track))

    def test_existing_off_topic_examples_are_rejected_for_their_sessions(self):
        examples = {
            "khai_mac": "Crying Alone - Sad & Emotional Piano Song",
            "trao_thuong": "KHÚC HÁT MỪNG SINH NHẬT",
            "game1": "REED Background Music for Videos",
            "game2": "Motivational Music to Raise Your Energy Levels",
            "quay_thuong": "Bayern Munich vs Real Madrid Analysis",
            "khai_tiec": "3 Minute Countdown Disco Timer",
        }

        for session_key, title in examples.items():
            with self.subTest(session=session_key):
                self.assertFalse(
                    is_track_title_valid(
                        title,
                        SESSIONS[session_key]["tracks"][0],
                    )
                )


class PlaybackEndDetectionTests(unittest.TestCase):
    def test_does_not_advance_when_a_track_stops_before_its_duration(self):
        self.assertFalse(should_advance_track("stopped", 4, 240))
        self.assertFalse(should_advance_track("stopped", 120, 240))
        self.assertFalse(should_advance_track("playing", 240, 240))

    def test_advances_only_after_track_duration_and_startup_grace(self):
        self.assertFalse(should_advance_track("stopped", 4, 240))
        self.assertTrue(should_advance_track("stopped", 239, 240))
        self.assertFalse(should_advance_track("stopped", 240, None))


if __name__ == "__main__":
    unittest.main()
