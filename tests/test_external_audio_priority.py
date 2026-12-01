import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from ui.main_window import MainWindow


class FakePlaybackController:
    def __init__(self):
        self.is_playing = True
        self.is_paused = False
        self.pause_calls = 0
        self.resume_calls = 0

    @property
    def is_active(self):
        return self.is_playing or self.is_paused

    def pause(self):
        self.pause_calls += 1
        self.is_playing = False
        self.is_paused = True

    def resume(self):
        self.resume_calls += 1
        self.is_playing = True
        self.is_paused = False


class ExternalAudioPriorityTests(unittest.TestCase):
    def make_window(self, detector, playback=None):
        window = MainWindow.__new__(MainWindow)
        window._closed = False
        window._external_audio_detector = detector
        window._external_audio_active = False
        window._external_audio_poll_callback = None
        window._music_paused_for_external_audio = False
        window.playback_controller = playback or FakePlaybackController()
        window.root = SimpleNamespace(after=Mock(return_value="next-poll"))
        window._set_music_button = Mock()
        window.set_status = Mock()
        window._is_video_active = Mock(return_value=False)
        window._select_volume_section = Mock()
        return window

    def test_play_request_is_blocked_while_external_audio_is_active(self):
        playback = FakePlaybackController()
        window = self.make_window(lambda: True, playback)
        window.get_current_filepath = Mock(return_value="track.mp3")
        window.audio_service = SimpleNamespace(available=True)
        playback.start = Mock()

        window.play_current()

        playback.start.assert_not_called()
        self.assertTrue(playback.is_paused)
        window.set_status.assert_called_with(
            "Nhạc YEP tạm dừng: ứng dụng khác đang phát âm thanh",
            "#F59E0B",
        )

    def test_toggle_does_not_resume_while_external_audio_is_active(self):
        playback = FakePlaybackController()
        playback.is_playing = False
        playback.is_paused = True
        window = self.make_window(lambda: True, playback)

        window.toggle_play()

        self.assertEqual(playback.resume_calls, 0)
        self.assertTrue(playback.is_paused)

    def test_external_audio_pauses_then_resumes_yep_music(self):
        active = True
        window = self.make_window(lambda: active)

        window._poll_external_audio()
        self.assertTrue(window.playback_controller.is_paused)
        self.assertTrue(window._music_paused_for_external_audio)

        active = False
        window._poll_external_audio()
        self.assertTrue(window.playback_controller.is_playing)
        self.assertFalse(window._music_paused_for_external_audio)
        self.assertEqual(window.playback_controller.resume_calls, 1)

    def test_auto_resume_waits_until_video_ends(self):
        window = self.make_window(lambda: True)
        window._poll_external_audio()
        window._is_video_active.return_value = True

        window._external_audio_detector = lambda: False
        window._poll_external_audio()
        self.assertTrue(window.playback_controller.is_paused)

        window._is_video_active.return_value = False
        window._resume_music_paused_for_external_audio()
        self.assertTrue(window.playback_controller.is_playing)

    def test_manual_pause_cancels_automatic_resume(self):
        window = self.make_window(lambda: True)
        window._poll_external_audio()
        window.audio_service = SimpleNamespace(available=True)
        window._select_volume_section = Mock()

        window.pause_music()
        window._external_audio_detector = lambda: False
        window._poll_external_audio()

        self.assertFalse(window.playback_controller.is_playing)
        self.assertFalse(window._music_paused_for_external_audio)
        self.assertEqual(window.playback_controller.resume_calls, 0)

    def test_poll_stops_if_detector_has_been_disabled(self):
        window = self.make_window(lambda: True)
        window._external_audio_detector = None

        window._poll_external_audio()

        window.root.after.assert_not_called()
        self.assertEqual(window.playback_controller.pause_calls, 0)


if __name__ == "__main__":
    unittest.main()
