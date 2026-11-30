import os
import tempfile
import unittest
from types import SimpleNamespace

from services.audio_service import VlcAudioService


class FakeState:
    NothingSpecial = "nothing"
    Opening = "opening"
    Buffering = "buffering"
    Playing = "playing"
    Paused = "paused"
    Stopped = "stopped"
    Ended = "ended"
    Error = "error"


class FakeMedia:
    def __init__(self, path):
        self.path = path
        self.release_count = 0

    def release(self):
        self.release_count += 1


class FakePlayer:
    def __init__(self):
        self.state = FakeState.Stopped
        self.media = None
        self.calls = []
        self.release_count = 0

    def set_media(self, media):
        self.media = media
        self.calls.append(("set_media", media))

    def play(self):
        self.state = FakeState.Playing
        self.calls.append(("play",))
        return 0

    def set_pause(self, paused):
        self.state = FakeState.Paused if paused else FakeState.Playing
        self.calls.append(("set_pause", paused))

    def stop(self):
        self.state = FakeState.Stopped
        self.calls.append(("stop",))

    def audio_set_volume(self, value):
        self.calls.append(("volume", value))
        return 0

    def get_state(self):
        return self.state

    def release(self):
        self.release_count += 1


class FakeRuntime:
    def __init__(self):
        self.vlc = SimpleNamespace(State=FakeState)
        self.players = []
        self.media = []

    def create_player(self):
        player = FakePlayer()
        self.players.append(player)
        return player

    def create_media(self, path):
        media = FakeMedia(path)
        self.media.append(media)
        return media


class VlcAudioServiceTests(unittest.TestCase):
    def setUp(self):
        self.runtime = FakeRuntime()

    def test_two_services_share_runtime_but_own_independent_players(self):
        music = VlcAudioService(self.runtime)
        video = VlcAudioService(self.runtime)
        self.assertTrue(music.available)
        self.assertTrue(video.available)
        self.assertEqual(len(self.runtime.players), 2)
        self.assertIsNot(music._player, video._player)

    def test_unicode_load_and_complete_streaming_lifecycle(self):
        service = VlcAudioService(self.runtime)
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "nhạc-東京.mp3")
            with open(path, "wb") as audio:
                audio.write(b"audio")
            service.load(path)
            self.assertEqual(self.runtime.media[0].path, os.path.abspath(path))
            self.assertEqual(service.get_mode(), "stopped")
            service.play()
            self.assertEqual(service.get_mode(), "playing")
            service.pause()
            self.assertEqual(service.get_mode(), "paused")
            service.unpause()
            self.assertEqual(service.get_mode(), "playing")
            service.stop()
            self.assertEqual(service.get_mode(), "stopped")

    def test_volume_is_clamped_and_converted_to_libvlc_percent(self):
        service = VlcAudioService(self.runtime)
        service.set_volume(2)
        service.set_volume(-1)
        self.assertEqual(service.volume, 0.0)
        self.assertEqual(
            [call for call in service._player.calls if call[0] == "volume"],
            [("volume", 50), ("volume", 100), ("volume", 0)],
        )

    def test_missing_file_does_not_replace_current_media(self):
        service = VlcAudioService(self.runtime)
        with self.assertRaises(FileNotFoundError):
            service.load("missing.mp3")
        self.assertIsNone(service._media)

    def test_ended_and_error_states_map_to_stopped(self):
        service = VlcAudioService(self.runtime)
        service._player.state = FakeState.Ended
        self.assertEqual(service.get_mode(), "stopped")
        service._player.state = FakeState.Error
        self.assertEqual(service.get_mode(), "stopped")

    def test_opening_and_buffering_map_to_playing(self):
        service = VlcAudioService(self.runtime)
        for state in (FakeState.Opening, FakeState.Buffering):
            service._player.state = state
            self.assertEqual(service.get_mode(), "playing")

    def test_cleanup_releases_media_and_player_once(self):
        service = VlcAudioService(self.runtime)
        with tempfile.NamedTemporaryFile(suffix=".mp3") as audio:
            service.load(audio.name)
        media = service._media
        player = service._player
        service.close()
        service.close()
        self.assertEqual(media.release_count, 1)
        self.assertEqual(player.release_count, 1)
        self.assertFalse(service.available)


if __name__ == "__main__":
    unittest.main()
