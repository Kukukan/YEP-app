import io
import os
import tempfile
import unittest

from domain import (
    SESSIONS,
    select_video_in_duration_range,
    should_advance_track,
)
from services.music_library import map_session_files
from services.video_service import (
    VIDEO_FRAME_SIZE,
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


class ReadVideoFrameTests(unittest.TestCase):
    def test_reads_rgb_frame_and_builds_tk_ppm_data(self):
        frame_data = bytes(VIDEO_FRAME_SIZE)

        self.assertEqual(
            read_video_frame(io.BytesIO(frame_data)),
            b"P6\n520 260\n255\n" + frame_data,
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
            slots = map_session_files(folder, tracks)

            self.assertEqual(os.path.basename(slots[0]), "01_first.mp3")
            self.assertEqual(os.path.basename(slots[1]), "loose.mp3")
            self.assertIsNone(slots[2])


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
