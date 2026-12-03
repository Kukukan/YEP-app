import unittest
from unittest.mock import patch

from controllers.playback_controller import PlaybackController


class FakeAudioPlayer:
    available = True

    def __init__(self):
        self.mode = "stopped"
        self.calls = []
        self.volume_ready = True

    def load(self, path):
        self.calls.append(("load", path))
        self.mode = "stopped"

    def play(self):
        self.calls.append(("play",))
        self.mode = "playing"

    def pause(self):
        self.calls.append(("pause",))

    def unpause(self):
        self.calls.append(("unpause",))

    def stop(self):
        self.calls.append(("stop",))

    def set_volume(self, value):
        self.calls.append(("volume", value))
        return self.volume_ready and self.mode in ("playing", "paused")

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

    def test_start_retries_volume_until_vlc_audio_output_is_ready(self):
        self.audio.volume_ready = False
        self.controller.start("track.mp3", 0.4, 180)
        apply_volume = self.scheduled[-2][1]

        self.audio.volume_ready = True
        apply_volume()

        self.assertEqual(self.audio.calls.count(("volume", 0.4)), 3)

    def test_delayed_volume_retry_uses_music_level_restored_after_video(self):
        music_volume = [0.3]
        self.audio.volume_ready = False
        controller = PlaybackController(
            self.audio,
            lambda delay, callback: self.scheduled.append((delay, callback)),
            lambda: self.finished.append(True),
            lambda mode, elapsed, error: self.early_stops.append(
                (mode, elapsed, error)
            ),
            self.errors.append,
            volume_provider=lambda: music_volume[0],
        )

        controller.start("track.mp3", 0.3, 180)
        delayed_apply = self.scheduled[-2][1]
        music_volume[0] = 0.45
        self.audio.volume_ready = True

        delayed_apply()

        self.assertEqual(self.audio.calls[-1], ("volume", 0.45))

    def test_exhausted_volume_retry_reports_an_error(self):
        self.audio.volume_ready = False
        self.controller.start("track.mp3", 0.4, 180)
        callback = self.scheduled[-2][1]

        for _ in range(39):
            callback()
            callback = self.scheduled[-1][1]
        callback()

        self.assertEqual(len(self.errors), 1)
        self.assertIn("audio output", str(self.errors[0]))


if __name__ == "__main__":
    unittest.main()
