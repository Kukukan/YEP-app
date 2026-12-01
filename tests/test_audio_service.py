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
    def __init__(self, play_results=None, play_states=None):
        self.state = FakeState.Stopped
        self.media = None
        self.calls = []
        self.release_count = 0
        self.play_results = list(play_results or [0])
        self.play_states = list(play_states or [FakeState.Playing])
        self.volume_result = 0
        self.mute_result = None
        self.muted = False
        self.mute_state = None

    def set_media(self, media):
        self.media = media
        self.calls.append(("set_media", media))

    def play(self):
        self.calls.append(("play",))
        self.state = self.play_states.pop(0) if self.play_states else FakeState.Playing
        return self.play_results.pop(0) if self.play_results else 0

    def set_pause(self, paused):
        self.state = FakeState.Paused if paused else FakeState.Playing
        self.calls.append(("set_pause", paused))

    def stop(self):
        self.state = FakeState.Stopped
        self.calls.append(("stop",))

    def audio_set_volume(self, value):
        self.calls.append(("volume", value))
        return self.volume_result

    def audio_set_mute(self, value):
        self.calls.append(("mute", value))
        if self.mute_result in (None, 0):
            self.muted = bool(value)
        return self.mute_result

    def audio_get_mute(self):
        if self.mute_state is not None:
            return self.mute_state
        return int(self.muted)

    def audio_output_device_set(self, module, device):
        self.calls.append(("device", module, device))
        return None

    def audio_output_device_get(self):
        return None

    def get_state(self):
        return self.state

    def release(self):
        self.release_count += 1


class FakeRuntime:
    def __init__(self):
        self.vlc = SimpleNamespace(State=FakeState)
        self.players = []
        self.media = []
        self.player_factory = FakePlayer

    def create_player(self):
        player = self.player_factory()
        self.players.append(player)
        return player

    def create_media(self, path):
        media = FakeMedia(path)
        self.media.append(media)
        return media


class VlcAudioServiceTests(unittest.TestCase):
    def setUp(self):
        self.runtime = FakeRuntime()

    @staticmethod
    def _audio_file(folder, name="probe.mp3"):
        path = os.path.join(folder, name)
        with open(path, "wb") as stream:
            stream.write(b"probe")
        return path

    def test_play_always_unmutes_and_reapplies_volume(self):
        service = VlcAudioService(self.runtime)
        with tempfile.TemporaryDirectory() as folder:
            service.load(self._audio_file(folder))
            service.set_volume(0.37)
            player = service._player
            player.calls.clear()
            service.play()
        self.assertEqual(
            player.calls[:4],
            [
                ("play",),
                ("device", None, None),
                ("mute", False),
                ("volume", 37),
            ],
        )

    def test_player_is_created_lazily_on_first_load(self):
        service = VlcAudioService(self.runtime)
        self.assertTrue(service.available)
        self.assertEqual(self.runtime.players, [])
        service.set_volume(0.35)
        with tempfile.TemporaryDirectory() as folder:
            service.load(self._audio_file(folder))
        self.assertEqual(len(self.runtime.players), 2)
        service.play()
        self.assertIn(("volume", 35), service._player.calls)

    def test_volume_failure_is_reported(self):
        service = VlcAudioService(self.runtime)
        service._ensure_player()
        service._player.volume_result = -1
        with self.assertRaisesRegex(RuntimeError, "audio_set_volume"):
            service.set_volume(0.25)

    def test_mute_failure_is_reported_during_player_creation(self):
        def factory():
            player = FakePlayer()
            player.mute_result = -1
            return player
        self.runtime.player_factory = factory
        service = VlcAudioService(self.runtime)
        with tempfile.TemporaryDirectory() as folder:
            service.load(self._audio_file(folder))
            with self.assertRaisesRegex(RuntimeError, "sau một lần"):
                service.play()

    def test_unknown_mute_state_before_playback_is_not_device_failure(self):
        def factory():
            player = FakePlayer()
            player.mute_state = -1
            return player

        self.runtime.player_factory = factory
        service = VlcAudioService(self.runtime)
        with tempfile.TemporaryDirectory() as folder:
            service.load(self._audio_file(folder))

        self.assertTrue(service.available)
        self.assertIsNotNone(service._player)

    def test_stale_player_is_recreated_and_retried_once(self):
        count = [0]
        def factory():
            count[0] += 1
            if count[0] == 2:
                return FakePlayer(play_states=[FakeState.Error])
            return FakePlayer()
        self.runtime.player_factory = factory
        service = VlcAudioService(self.runtime)
        with tempfile.TemporaryDirectory() as folder:
            service.load(self._audio_file(folder))
            stale = service._player
            service.play()
        self.assertEqual(len(self.runtime.players), 3)
        self.assertEqual(stale.release_count, 1)
        self.assertEqual(self.runtime.players[-1].calls.count(("play",)), 1)

    def test_retry_failure_raises_without_looping(self):
        count = [0]
        def factory():
            count[0] += 1
            if count[0] >= 2:
                return FakePlayer(play_states=[FakeState.Error])
            return FakePlayer()
        self.runtime.player_factory = factory
        service = VlcAudioService(self.runtime)
        with tempfile.TemporaryDirectory() as folder:
            service.load(self._audio_file(folder))
            with self.assertRaisesRegex(RuntimeError, "sau một lần"):
                service.play()
        self.assertEqual(len(self.runtime.players), 3)

    def test_recreate_and_close_release_media_only_once(self):
        count = [0]
        def factory():
            count[0] += 1
            if count[0] == 2:
                return FakePlayer(play_states=[FakeState.Error])
            return FakePlayer()
        self.runtime.player_factory = factory
        service = VlcAudioService(self.runtime)
        with tempfile.TemporaryDirectory() as folder:
            service.load(self._audio_file(folder))
            media = service._media
            service.play()
            service.close()
            service.close()
        self.assertEqual(media.release_count, 1)

    def test_pause_resume_stop_and_get_mode_remain_compatible(self):
        service = VlcAudioService(self.runtime)
        with tempfile.TemporaryDirectory() as folder:
            service.load(self._audio_file(folder))
            service.play()
            self.assertEqual(service.get_mode(), "playing")
            service.pause()
            self.assertEqual(service.get_mode(), "paused")
            service.unpause()
            self.assertEqual(service.get_mode(), "playing")
            service.stop()
            self.assertEqual(service.get_mode(), "stopped")

    def test_two_services_share_runtime_but_own_independent_players(self):
        music = VlcAudioService(self.runtime)
        video = VlcAudioService(self.runtime)
        self.assertTrue(music.available)
        self.assertTrue(video.available)
        music._ensure_player()
        video._ensure_player()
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
        service._ensure_player()
        service.set_volume(2)
        service.set_volume(-1)
        self.assertEqual(service.volume, 0.0)
        self.assertEqual(
            [call for call in service._player.calls if call[0] == "volume"],
            [("volume", 100), ("volume", 0)],
        )

    def test_missing_file_does_not_replace_current_media(self):
        service = VlcAudioService(self.runtime)
        with self.assertRaises(FileNotFoundError):
            service.load("missing.mp3")
        self.assertIsNone(service._media)

    def test_ended_and_error_states_map_to_stopped(self):
        service = VlcAudioService(self.runtime)
        service._ensure_player()
        service._player.state = FakeState.Ended
        self.assertEqual(service.get_mode(), "stopped")
        service._player.state = FakeState.Error
        self.assertEqual(service.get_mode(), "stopped")

    def test_opening_and_buffering_map_to_playing(self):
        service = VlcAudioService(self.runtime)
        service._ensure_player()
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
