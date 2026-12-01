import unittest
from unittest.mock import patch

from controllers.playback_controller import PlaybackController


class FakeAudioPlayer:
    available = True

    def __init__(self):
        self.mode = "playing"
        self.calls = []

    def load(self, path):
        self.calls.append(("load", path))

    def play(self):
        self.calls.append(("play",))

    def pause(self):
        self.calls.append(("pause",))

    def unpause(self):
        self.calls.append(("unpause",))

    def stop(self):
        self.calls.append(("stop",))

    def set_volume(self, value):
        self.calls.append(("volume", value))

    def get_mode(self):
        return self.mode


class PlaybackControllerTests(unittest.TestCase):
    def setUp(self):
        self.audio = FakeAudioPlayer()
        self.scheduled = []
        self.finished = []
        self.early_stops = []
        self.errors = []
        self.controller = PlaybackController(
            self.audio,
            lambda delay, callback: self.scheduled.append((delay, callback)),
            lambda: self.finished.append(True),
            lambda mode, elapsed, error: self.early_stops.append(
                (mode, elapsed, error)
            ),
            self.errors.append,
        )

    def test_pause_resume_preserves_elapsed_track_time(self):
        with patch(
            "controllers.playback_controller.time.monotonic",
            side_effect=[10, 20, 30, 40],
        ):
            self.controller.start("track.mp3", 0.4, 180)
            self.controller.pause()
            self.controller.resume()
            elapsed = self.controller.get_elapsed()

        self.assertEqual(elapsed, 20)
        self.assertTrue(self.controller.is_playing)
        self.assertFalse(self.controller.is_paused)

    def test_early_stop_reports_error_without_advancing_track(self):
        self.controller.start("track.mp3", 0.4, 180)
        self.controller.track_started_at = 0
        self.audio.mode = "stopped"

        with patch("controllers.playback_controller.time.monotonic", return_value=20):
            self.controller.check_music_end()

        self.assertEqual(self.finished, [])
        self.assertEqual(self.early_stops, [("stopped", 20, None)])
        self.assertFalse(self.controller.is_active)

    def test_track_end_advances_only_after_duration(self):
        self.controller.start("track.mp3", 0.4, 180)
        self.controller.track_started_at = 0
        self.audio.mode = "stopped"

        with patch("controllers.playback_controller.time.monotonic", return_value=179):
            self.controller.check_music_end()

        self.assertEqual(self.finished, [True])
        self.assertEqual(self.early_stops, [])
        self.assertFalse(self.controller.is_active)

    def test_stale_scheduled_check_cannot_finish_replacement_track(self):
        self.controller.start("first.mp3", 0.4, 180)
        stale = self.scheduled[-1][1]
        self.controller.start("second.mp3", 0.4, 180)
        self.controller.track_started_at = 0
        self.audio.mode = "stopped"

        with patch(
            "controllers.playback_controller.time.monotonic",
            return_value=200,
        ):
            stale()

        self.assertEqual(self.finished, [])
        self.assertTrue(self.controller.is_playing)


if __name__ == "__main__":
    unittest.main()
