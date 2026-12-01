import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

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
        self.options = []
        self.release_count = 0

    def add_option(self, option):
        self.options.append(option)

    def release(self):
        self.release_count += 1


class FakePlayer:
    def __init__(self, play_results=None, play_states=None):
        self.state = FakeState.Stopped
        self.state_queries = 0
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
        if self.media is None:
            return -1
        if self.state not in (FakeState.Playing, FakeState.Paused):
            return -1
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
        self.state_queries += 1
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
            media = service._media
            self.assertEqual(
                [call for call in player.calls if call[0] == "device"],
                [("device", None, None)],
            )
            self.assertEqual(media.options, [":file-caching=0"])
            player.calls.clear()
            service.play()
        self.assertEqual(
            player.calls,
            [("mute", False), ("play",), ("volume", 37)],
        )

    def test_player_is_created_before_first_load(self):
        service = VlcAudioService(self.runtime)
        self.assertTrue(service.available)
        self.assertEqual(len(self.runtime.players), 1)
        service.set_volume(0.35)
        with tempfile.TemporaryDirectory() as folder:
            service.load(self._audio_file(folder))
        self.assertEqual(len(self.runtime.players), 1)
        service.play()
        self.assertIn(("volume", 35), service._player.calls)

    def test_loading_another_track_reuses_player_and_releases_old_media(self):
        service = VlcAudioService(self.runtime)
        with tempfile.TemporaryDirectory() as folder:
            first_path = self._audio_file(folder, "first.mp3")
            second_path = self._audio_file(folder, "second.mp3")
            service.load(first_path)
            player = service._player
            first_media = service._media

            service.load(second_path)

        self.assertIs(service._player, player)
        self.assertEqual(len(self.runtime.players), 1)
        self.assertEqual(first_media.release_count, 1)
        self.assertEqual(service._media.path, os.path.abspath(second_path))
        service.close()

    def test_play_does_not_block_waiting_for_startup_state(self):
        self.runtime.player_factory = lambda: FakePlayer(
            play_states=[FakeState.NothingSpecial]
        )
        service = VlcAudioService(self.runtime)
        with tempfile.TemporaryDirectory() as folder:
            service.load(self._audio_file(folder))
            player = service._player
            with patch("time.sleep", side_effect=AssertionError("blocking wait")):
                service.play()

        self.assertEqual(player.state_queries, 1)
        self.assertEqual(len(self.runtime.players), 1)

    def test_play_does_not_retry_while_vlc_state_is_transitioning(self):
        for state in (FakeState.Stopped, FakeState.Ended):
            with self.subTest(state=state):
                runtime = FakeRuntime()
                runtime.player_factory = lambda state=state: FakePlayer(
                    play_states=[state]
                )
                service = VlcAudioService(runtime)
                with tempfile.TemporaryDirectory() as folder:
                    service.load(self._audio_file(folder))
                    player = service._player
                    service.play()

                self.assertEqual(len(runtime.players), 1)
                self.assertEqual(player.calls.count(("play",)), 1)
                service.close()

    def test_play_does_not_restart_after_libvlc_accepts_play(self):
        self.runtime.player_factory = lambda: FakePlayer(
            play_states=[FakeState.Error]
        )
        service = VlcAudioService(self.runtime)
        with tempfile.TemporaryDirectory() as folder:
            service.load(self._audio_file(folder))
            player = service._player
            service.play()

        self.assertEqual(len(self.runtime.players), 1)
        self.assertEqual(player.calls.count(("play",)), 1)
        service.close()

    def test_play_exception_does_not_trigger_a_second_start(self):
        class PlayerRaisesAfterPlay(FakePlayer):
            def play(self):
                super().play()
                raise RuntimeError("late play error")

        self.runtime.player_factory = PlayerRaisesAfterPlay
        service = VlcAudioService(self.runtime)
        with tempfile.TemporaryDirectory() as folder:
            service.load(self._audio_file(folder))
            player = service._player
            with self.assertRaisesRegex(RuntimeError, "late play error"):
                service.play()

        self.assertEqual(len(self.runtime.players), 1)
        self.assertEqual(player.calls.count(("play",)), 1)
        service.close()

    def test_volume_failure_is_reported(self):
        service = VlcAudioService(self.runtime)
        with tempfile.TemporaryDirectory() as folder:
            service.load(self._audio_file(folder))
        service._player.state = FakeState.Playing
        service._player.volume_result = -2
        with self.assertRaisesRegex(RuntimeError, "audio_set_volume"):
            service.set_volume(0.25)

    def test_volume_is_retried_after_libvlc_initializes_its_audio_output(self):
        service = VlcAudioService(self.runtime)
        with tempfile.TemporaryDirectory() as folder:
            service.load(self._audio_file(folder))
        service._player.state = FakeState.Playing
        service._player.volume_result = -1

        self.assertFalse(service.set_volume(0.3))
        self.assertTrue(service._volume_pending)

        service._player.volume_result = 0
        self.assertTrue(service.set_volume(0.3))
        self.assertFalse(service._volume_pending)

    def test_volume_after_stop_is_cached_until_media_is_loaded_again(self):
        service = VlcAudioService(self.runtime)
        with tempfile.TemporaryDirectory() as folder:
            service.load(self._audio_file(folder, "first.mp3"))
            service.play()
            player = service._player
            service.stop()
            player.calls.clear()

            service.set_volume(0.3)

            self.assertEqual(service.volume, 0.3)
            self.assertNotIn(("volume", 30), player.calls)
            service.load(self._audio_file(folder, "second.mp3"))
            service.play()

        self.assertIn(("volume", 30), player.calls)

    def test_mute_failure_is_reported_without_playing(self):
        def factory():
            player = FakePlayer()
            player.mute_result = -1
            return player
        self.runtime.player_factory = factory
        service = VlcAudioService(self.runtime)
        with tempfile.TemporaryDirectory() as folder:
            service.load(self._audio_file(folder))
            player = service._player
            with self.assertRaisesRegex(RuntimeError, "audio_set_mute"):
                service.play()
        self.assertEqual(len(self.runtime.players), 1)
        self.assertNotIn(("play",), player.calls)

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

    def test_play_failure_is_reported_without_recreating_player(self):
        self.runtime.player_factory = lambda: FakePlayer(play_results=[-1])
        service = VlcAudioService(self.runtime)
        with tempfile.TemporaryDirectory() as folder:
            service.load(self._audio_file(folder))
            player = service._player
            with self.assertRaisesRegex(RuntimeError, "play returned -1"):
                service.play()
        self.assertEqual(len(self.runtime.players), 1)
        self.assertEqual(player.calls.count(("play",)), 1)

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
        with tempfile.TemporaryDirectory() as folder:
            service.load(self._audio_file(folder))
            service._player.state = FakeState.Playing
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
