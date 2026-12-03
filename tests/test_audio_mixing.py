import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from services.media_volume_service import MediaVolumeService
from ui.main_window import MainWindow


class AudioMixingTests(unittest.TestCase):
    def test_playback_is_not_blocked_by_another_audio_session(self):
        window = MainWindow.__new__(MainWindow)
        window._select_volume_section = Mock()
        window._is_video_active = Mock(return_value=False)
        window.audio_service = SimpleNamespace(
            available=True,
            set_volume=Mock(return_value=True),
        )
        window.volume_service = MediaVolumeService(
            window.audio_service,
            SimpleNamespace(set_volume=Mock()),
        )
        window.current_session = "game1"
        window.current_track_idx = 0
        window.music_volume = 60
        window.local_durations = {"game1": [180]}
        window.get_current_filepath = Mock(return_value="track.mp3")
        window.get_track_title = Mock(return_value="Track")
        window._format_now_playing_title = Mock(return_value="Track")
        window.playback_controller = SimpleNamespace(start=Mock())
        window.now_playing = SimpleNamespace(config=Mock())
        window._set_music_button = Mock()
        window.set_status = Mock()

        window.play_current()

        window.playback_controller.start.assert_called_once_with(
            "track.mp3",
            0.6,
            180,
        )


if __name__ == "__main__":
    unittest.main()
