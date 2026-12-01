import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from services.video_renderer import VlcProjectorRenderer
from tests.runtime_smoke import _wait_for_audio_metadata, _wait_for_video_progress


class FakeEventManager:
    def __init__(self):
        self.callbacks = {}

    def event_attach(self, event_type, callback):
        self.callbacks[event_type] = callback

    def event_detach(self, event_type):
        self.callbacks.pop(event_type, None)


class FakeMedia:
    def __init__(self, path):
        self.path = path
        self.release_count = 0
        self.options = []

    def add_option(self, option):
        self.options.append(option)

    def release(self):
        self.release_count += 1


class FakePlayer:
    def __init__(self):
        self.media = None
        self.hwnd = None
        self.scale = None
        self.volume = None
        self.calls = []
        self.pause_values = []
        self.stop_count = 0
        self.release_count = 0
        self.muted = False
        self.output_device_calls = []
        self.time = 0
        self.set_times = []
        self.play_result = 0
        self.manager = FakeEventManager()
        self.state = "stopped"
        self.state_queries = 0
        self.track_count = 2
        self.track = 1
        self.track_descriptions = [(1, "Audio")]
        self.selected_tracks = []
        self.device_result = None
        self.mute_result = None
        self.volume_result = 0
        self.fixed_time = None

    def set_media(self, media):
        self.media = media

    def set_hwnd(self, hwnd):
        self.hwnd = hwnd

    def video_set_scale(self, scale):
        self.scale = scale

    def audio_set_volume(self, value):
        self.volume = value
        self.calls.append(("volume", value))
        return self.volume_result

    def audio_set_mute(self, value):
        self.muted = value
        self.calls.append(("mute", value))
        return self.mute_result

    def audio_get_mute(self):
        return self.muted

    def audio_output_device_set(self, module, device):
        self.output_device_calls.append((module, device))
        self.calls.append(("device", module, device))
        return self.device_result

    def get_time(self):
        if self.fixed_time is not None:
            return self.fixed_time
        current = self.time
        if self.state == "playing":
            self.time += 25
        return current

    def set_time(self, value):
        self.set_times.append(value)

    def event_manager(self):
        return self.manager

    def play(self):
        self.state = "playing"
        self.time = 1
        self.calls.append(("play",))
        return self.play_result

    def set_pause(self, value):
        self.pause_values.append(value)

    def stop(self):
        self.stop_count += 1
        self.state = "stopped"

    def get_state(self):
        self.state_queries += 1
        return self.state

    def audio_get_track_count(self):
        return self.track_count

    def audio_get_track(self):
        return self.track

    def audio_get_track_description(self):
        return self.track_descriptions

    def audio_set_track(self, track):
        self.track = track
        self.selected_tracks.append(track)
        return 0

    def release(self):
        self.release_count += 1


class FakeRuntime:
    def __init__(self, available=True):
        self.available = available
        self.error = None if available else RuntimeError('missing runtime')
        self.vlc = SimpleNamespace(
            State=SimpleNamespace(
                NothingSpecial="nothing",
                Opening="opening",
                Buffering="buffering",
                Playing="playing",
                Stopped="stopped",
                Ended="ended",
                Error="error",
            ),
            EventType=SimpleNamespace(
                MediaPlayerEndReached='ended',
                MediaPlayerEncounteredError='error',
            )
        )
        self.players = []
        self.media = []

    def create_player(self):
        player = FakePlayer()
        self.players.append(player)
        return player

    def create_media(self, path):
        media = FakeMedia(os.path.abspath(path))
        self.media.append(media)
        return media


class FakeWindow:
    def __init__(self, root):
        self.root = root
        self.calls = []
        self.destroy_count = 0

    def withdraw(self):
        self.calls.append(('withdraw',))

    def configure(self, **kwargs):
        self.calls.append(('configure', kwargs))

    def overrideredirect(self, value):
        self.calls.append(('overrideredirect', value))

    def attributes(self, *args):
        self.calls.append(('attributes',) + args)

    def update_idletasks(self):
        self.calls.append(('update_idletasks',))

    def deiconify(self):
        self.calls.append(('deiconify',))

    def winfo_id(self):
        return 4242

    def destroy(self):
        self.destroy_count += 1


class FakeRoot:
    def __init__(self):
        self.scheduled = []

    def after(self, delay, callback):
        token = f'after-{len(self.scheduled)}'
        self.scheduled.append((delay, callback, token))
        return token

    def after_cancel(self, token):
        self.scheduled = [
            scheduled for scheduled in self.scheduled
            if scheduled[2] != token
        ]


class VlcProjectorRendererTests(unittest.TestCase):
    def setUp(self):
        self.root = FakeRoot()
        self.runtime = FakeRuntime()
        self.renderer = VlcProjectorRenderer(self.root, self.runtime)

    def start_renderer(self, on_finished=None, on_error=None, preview_hwnd=None, on_preview_error=None):
        handle = tempfile.NamedTemporaryFile(suffix='.mp4', delete=False)
        handle.close()
        self.addCleanup(lambda: os.path.exists(handle.name) and os.remove(handle.name))
        bounds = (-1920, 0, 1920, 1080)
        with patch('services.video_renderer.os.name', 'nt'), patch(
            'services.video_renderer.tk.Toplevel', FakeWindow
        ), patch('services.video_renderer.place_window_on_display') as place:
            self.renderer.start(
                handle.name,
                bounds,
                preview_hwnd=preview_hwnd,
                on_finished=on_finished,
                on_error=on_error,
                on_preview_error=on_preview_error,
            )
        return bounds, place

    def test_native_repeat_is_applied_to_projector_and_preview_media(self):
        handle = tempfile.NamedTemporaryFile(suffix='.mp4', delete=False)
        handle.close()
        self.addCleanup(
            lambda: os.path.exists(handle.name) and os.remove(handle.name)
        )
        with patch('services.video_renderer.os.name', 'nt'), patch(
            'services.video_renderer.tk.Toplevel', FakeWindow
        ), patch('services.video_renderer.place_window_on_display'):
            self.renderer.start(
                handle.name,
                (-1920, 0, 1920, 1080),
                preview_hwnd=8181,
                repeat=True,
            )

        self.assertEqual(
            self.runtime.media[0].options,
            [':file-caching=300', ':input-repeat=65535'],
        )
        self.assertEqual(
            self.runtime.media[1].options,
            [':file-caching=300', ':no-audio', ':input-repeat=65535'],
        )
        self.assertTrue(self.renderer.is_native_repeat_active)

        self.renderer.stop()

        self.assertFalse(self.renderer.is_native_repeat_active)

    def test_start_binds_hwnd_places_monitor_and_uses_single_player_for_audio_video(self):
        bounds, place = self.start_renderer()
        player = self.runtime.players[0]

        place.assert_called_once_with(self.renderer._window, bounds)
        self.assertEqual(player.hwnd, 4242)
        self.assertEqual(player.scale, 0)
        self.assertEqual(player.volume, 50)
        self.assertIs(player.media, self.runtime.media[0])
        self.assertEqual(len(self.runtime.players), 1)
        self.assertTrue(self.renderer.is_playing)
        self.assertFalse(self.renderer.is_paused)

    def test_missing_display_renders_audio_video_directly_in_preview_host(self):
        handle = tempfile.NamedTemporaryFile(suffix=".mp4", delete=False)
        handle.close()
        self.addCleanup(
            lambda: os.path.exists(handle.name) and os.remove(handle.name)
        )
        with patch("services.video_renderer.os.name", "nt"), patch(
            "services.video_renderer.tk.Toplevel"
        ) as create_window, patch(
            "services.video_renderer.place_window_on_display"
        ) as place:
            self.renderer.start(handle.name, None, preview_hwnd=8181)

        player = self.runtime.players[0]
        self.assertEqual(len(self.runtime.players), 1)
        self.assertEqual(player.hwnd, 8181)
        self.assertEqual(player.volume, 50)
        self.assertEqual(
            self.runtime.media[0].options,
            [":file-caching=300"],
        )
        self.assertIsNone(self.renderer._window)
        self.assertTrue(self.renderer.is_playing)
        create_window.assert_not_called()
        place.assert_not_called()

        self.renderer.stop()
        self.assertEqual(player.release_count, 1)

    def test_start_does_not_block_waiting_for_pending_vlc_state(self):
        original_create = self.runtime.create_player

        def create_player():
            player = original_create()
            original_play = player.play

            def play():
                result = original_play()
                player.state = "nothing"
                return result

            player.play = play
            return player

        self.runtime.create_player = create_player
        handle = tempfile.NamedTemporaryFile(suffix=".mp4", delete=False)
        handle.close()
        self.addCleanup(
            lambda: os.path.exists(handle.name) and os.remove(handle.name)
        )
        with patch("services.video_renderer.os.name", "nt"), patch(
            "services.video_renderer.tk.Toplevel", FakeWindow
        ), patch("services.video_renderer.place_window_on_display"), patch(
            "time.sleep",
            side_effect=AssertionError("blocking wait"),
        ):
            self.renderer.start(handle.name, (0, 0, 1920, 1080))

        self.assertTrue(self.renderer.is_playing)
        self.assertEqual(self.runtime.players[0].state_queries, 1)

    def test_pause_resume_volume_and_stop_control_libvlc(self):
        self.start_renderer()
        player = self.runtime.players[0]
        media = self.runtime.media[0]
        window = self.renderer._window

        self.renderer.pause()
        self.assertTrue(self.renderer.is_paused)
        self.renderer.resume()
        self.renderer.set_volume(1.5)
        self.assertTrue(self.renderer.is_playing)
        self.assertEqual(player.pause_values, [1, 0])
        self.assertEqual(player.volume, 100)

        self.renderer.stop()
        self.renderer.stop()
        self.assertEqual(player.stop_count, 1)
        self.assertEqual(player.release_count, 1)
        self.assertEqual(media.release_count, 1)
        self.assertEqual(window.destroy_count, 1)
        self.assertFalse(self.renderer.is_playing)

    def test_projector_and_muted_preview_bind_separate_hwnds(self):
        self.start_renderer(preview_hwnd=8181)

        projector, preview = self.runtime.players
        self.assertEqual(projector.hwnd, 4242)
        self.assertEqual(projector.volume, 50)
        self.assertFalse(projector.muted)
        self.assertEqual(projector.output_device_calls, [(None, None)])
        self.assertEqual(preview.hwnd, 8181)
        self.assertFalse(preview.muted)
        self.assertIsNone(preview.volume)
        self.assertEqual(
            self.runtime.media[1].options,
            [":file-caching=300", ":no-audio"],
        )
        self.assertEqual(preview.output_device_calls, [])

    def test_preview_audio_controls_do_not_mutate_projector_audio(self):
        self.start_renderer(preview_hwnd=8181)

        projector, preview = self.runtime.players
        self.assertFalse(projector.muted)
        self.assertEqual(projector.volume, 50)
        self.assertFalse(preview.muted)
        self.assertIsNone(preview.volume)

    def test_projector_audio_is_unmuted_and_volume_is_reapplied(self):
        self.renderer.set_volume(0.35)
        self.start_renderer()

        projector = self.runtime.players[0]
        self.assertFalse(projector.muted)
        self.assertEqual(projector.volume, 35)
        self.assertEqual(projector.output_device_calls, [(None, None)])
        self.assertEqual(
            [call[0] for call in projector.calls],
            ["device", "mute", "volume", "play"],
        )

    def test_video_volume_change_does_not_reconfigure_audio_output(self):
        self.start_renderer()
        player = self.runtime.players[0]
        player.calls.clear()
        output_call_count = len(player.output_device_calls)

        self.renderer.set_volume(0.25)

        self.assertEqual(player.calls, [("volume", 25)])
        self.assertEqual(len(player.output_device_calls), output_call_count)

    def test_unknown_mute_state_does_not_fail_projector_start(self):
        original_create = self.runtime.create_player

        def create_player():
            player = original_create()
            player.audio_get_mute = lambda: -1
            return player

        self.runtime.create_player = create_player
        self.start_renderer()

        self.assertTrue(self.renderer.is_playing)
        self.assertEqual(len(self.runtime.players), 1)

    def test_playing_with_time_zero_is_accepted_without_retry(self):
        original_create = self.runtime.create_player

        def create_player():
            player = original_create()
            player.fixed_time = 0
            return player

        self.runtime.create_player = create_player
        self.start_renderer()

        self.assertTrue(self.renderer.is_playing)
        self.assertEqual(len(self.runtime.players), 1)

    def test_stress_progress_wait_accepts_coarse_vlc_clock_update(self):
        player = FakePlayer()
        player.state = "playing"
        samples = iter([0, 0, 0, 401])
        player.get_time = lambda: next(samples, 401)
        player.get_position = lambda: 0.0

        progressed, state, current_time, _position = _wait_for_video_progress(
            player,
            self.runtime.vlc.State,
            initial_time=0,
            initial_position=0.0,
            timeout=0.5,
        )

        self.assertTrue(progressed)
        self.assertEqual(state, "playing")
        self.assertEqual(current_time, 401)

    def test_stress_audio_metadata_wait_accepts_video_without_audio(self):
        player = FakePlayer()
        player.state = "playing"
        player.track_count = 0
        player.track = -1

        self.assertEqual(
            _wait_for_audio_metadata(player, self.runtime.vlc.State, timeout=0.1),
            (0, -1),
        )

    def test_error_state_retries_once_and_retry_does_not_loop(self):
        original_create = self.runtime.create_player

        def create_player():
            player = original_create()
            player.state_after_play = "error"
            original_play = player.play

            def play():
                result = original_play()
                player.state = player.state_after_play
                return result

            player.play = play
            return player

        self.runtime.create_player = create_player
        with self.assertRaisesRegex(RuntimeError, "sau một lần"):
            self.start_renderer()

        self.assertEqual(len(self.runtime.players), 2)
        self.assertEqual([player.release_count for player in self.runtime.players], [1, 1])

    def test_stopped_state_retries_once_then_succeeds(self):
        original_create = self.runtime.create_player
        count = [0]

        def create_player():
            player = original_create()
            count[0] += 1
            if count[0] == 1:
                original_play = player.play

                def play():
                    result = original_play()
                    player.state = "stopped"
                    return result

                player.play = play
            return player

        self.runtime.create_player = create_player
        self.start_renderer()

        self.assertEqual(len(self.runtime.players), 2)
        self.assertEqual(self.runtime.players[0].release_count, 1)
        self.assertTrue(self.renderer.is_playing)

    def test_default_output_unmute_and_volume_are_reapplied_on_replay(self):
        self.renderer.set_volume(0.35)
        self.start_renderer()
        first = self.runtime.players[0]
        self.start_renderer()
        second = self.runtime.players[1]

        for player in (first, second):
            self.assertEqual(player.output_device_calls, [(None, None)])
            self.assertFalse(player.muted)
            self.assertEqual(player.volume, 35)

    def test_stop_start_ten_cycles_releases_each_generation_once(self):
        players = []
        media = []
        for _cycle in range(10):
            self.start_renderer()
            players.append(self.runtime.players[-1])
            media.append(self.runtime.media[-1])
            self.renderer.stop()

        for player in players:
            self.assertEqual(player.stop_count, 1)
            self.assertEqual(player.release_count, 1)
        for item in media:
            self.assertEqual(item.release_count, 1)

    def test_audio_control_failures_retry_once(self):
        for attribute, result, message in (
            ("device_result", -1, "audio_output_device_set"),
            ("mute_result", -1, "audio_set_mute"),
            ("volume_result", -1, "audio_set_volume"),
        ):
            with self.subTest(attribute=attribute):
                root = FakeRoot()
                runtime = FakeRuntime()
                renderer = VlcProjectorRenderer(root, runtime)
                original_create = runtime.create_player

                def create_player():
                    player = original_create()
                    setattr(player, attribute, result)
                    return player

                runtime.create_player = create_player
                handle = tempfile.NamedTemporaryFile(suffix='.mp4', delete=False)
                handle.close()
                self.addCleanup(lambda path=handle.name: os.path.exists(path) and os.remove(path))
                with patch('services.video_renderer.os.name', 'nt'), patch(
                    'services.video_renderer.tk.Toplevel', FakeWindow
                ), patch('services.video_renderer.place_window_on_display'):
                    with self.assertRaisesRegex(RuntimeError, message):
                        renderer.start(handle.name, (0, 0, 1920, 1080))
                self.assertEqual(len(runtime.players), 2)

    def test_preview_drift_correction_and_single_pending_callback(self):
        self.start_renderer(preview_hwnd=8181)
        projector, preview = self.runtime.players
        self.assertEqual(len(self.root.scheduled), 1)

        self.renderer._schedule_preview_sync(self.renderer._generation)
        self.assertEqual(len(self.root.scheduled), 1)
        projector.time, preview.time = 1000, 800
        _, callback, _ = self.root.scheduled.pop()
        callback()
        self.assertEqual(preview.set_times, [])
        self.assertEqual(len(self.root.scheduled), 1)

        projector.time, preview.time = 2000, 1200
        _, callback, _ = self.root.scheduled.pop()
        callback()
        self.assertEqual(preview.set_times, [2000])
        self.assertEqual(len(self.root.scheduled), 1)

    def test_stop_invalidates_sync_and_releases_both_players_once(self):
        self.start_renderer(preview_hwnd=8181)
        projector, preview = self.runtime.players
        projector_media, preview_media = self.runtime.media

        self.renderer.stop()
        self.renderer.stop()

        self.assertEqual(self.root.scheduled, [])
        for item in (projector, preview):
            self.assertEqual(item.stop_count, 1)
            self.assertEqual(item.release_count, 1)
        for item in (projector_media, preview_media):
            self.assertEqual(item.release_count, 1)

    def test_stop_does_not_block_waiting_for_vlc_state(self):
        self.start_renderer(preview_hwnd=8181)
        projector, preview = self.runtime.players

        for player in (projector, preview):
            def stop_without_state_change(player=player):
                player.stop_count += 1

            player.stop = stop_without_state_change

        with patch(
            "time.sleep",
            side_effect=AssertionError("blocking wait while stopping video"),
        ):
            self.renderer.stop()

        for player in (projector, preview):
            self.assertEqual(player.stop_count, 1)
            self.assertEqual(player.release_count, 1)

    def test_preview_failure_does_not_stop_projector(self):
        original_create_player = self.runtime.create_player
        call_count = 0

        def create_player():
            nonlocal call_count
            player = original_create_player()
            call_count += 1
            if call_count == 2:
                player.play_result = -1
            return player

        self.runtime.create_player = create_player
        preview_error = Mock()
        self.start_renderer(preview_hwnd=8181, on_preview_error=preview_error)

        self.assertTrue(self.renderer.is_playing)
        self.assertIsNone(self.renderer._preview_player)
        _, callback, _ = self.root.scheduled.pop()
        callback()
        preview_error.assert_called_once()

    def test_start_stops_stale_player_before_replacement(self):
        self.start_renderer()
        stale_player = self.runtime.players[0]
        stale_media = self.runtime.media[0]
        self.start_renderer()

        self.assertEqual(stale_player.release_count, 1)
        self.assertEqual(stale_media.release_count, 1)
        self.assertEqual(len(self.runtime.players), 2)
        self.assertIs(self.renderer._player, self.runtime.players[1])

    def test_finished_and_error_events_are_marshaled_to_tk(self):
        finished = Mock()
        failed = Mock()
        self.start_renderer(finished, failed)
        manager = self.runtime.players[0].manager

        manager.callbacks['ended'](None)
        manager.callbacks['error'](None)
        self.assertEqual(len(self.root.scheduled), 2)
        for _, callback, _ in self.root.scheduled:
            callback()

        finished.assert_called_once_with()
        failed.assert_called_once()
        self.assertRegex(str(failed.call_args.args[0]), 'libVLC')

    def test_stale_callback_is_blocked_after_replacement(self):
        finished = Mock()
        self.start_renderer(on_finished=finished)
        stale_callback = self.runtime.players[0].manager.callbacks['ended']

        self.start_renderer()
        stale_callback(None)

        for _, callback, _ in list(self.root.scheduled):
            callback()
        finished.assert_not_called()

    def test_audio_track_is_selected_when_initial_track_is_unavailable(self):
        original_create = self.runtime.create_player

        def create_player():
            player = original_create()
            player.track = -1
            return player

        self.runtime.create_player = create_player
        self.start_renderer()

        self.assertEqual(self.runtime.players[0].selected_tracks, [1])

    def test_video_without_audio_is_allowed(self):
        original_create = self.runtime.create_player

        def create_player():
            player = original_create()
            player.track_count = 0
            player.track = -1
            player.track_descriptions = []
            return player

        self.runtime.create_player = create_player
        self.start_renderer()

        self.assertTrue(self.renderer.is_playing)
        self.assertEqual(self.runtime.players[0].selected_tracks, [])

    def test_missing_runtime_has_clear_error_and_no_fallback(self):
        renderer = VlcProjectorRenderer(self.root, FakeRuntime(available=False))
        with tempfile.NamedTemporaryFile(suffix='.mp4') as video, patch(
            'services.video_renderer.os.name', 'nt'
        ):
            self.assertFalse(renderer.available)
            with self.assertRaisesRegex(RuntimeError, 'missing runtime'):
                renderer.start(video.name, (0, 0, 1920, 1080))

    def test_invalid_monitor_bounds_and_missing_file_are_rejected(self):
        with patch('services.video_renderer.os.name', 'nt'):
            with self.assertRaises(FileNotFoundError):
                self.renderer.start('missing.mp4', (0, 0, 1920, 1080))
            with tempfile.NamedTemporaryFile(suffix='.mp4') as video:
                with self.assertRaises(ValueError):
                    self.renderer.start(video.name, (0, 0, 0, 1080))
                with self.assertRaisesRegex(ValueError, "preview"):
                    self.renderer.start(video.name, None)

if __name__ == '__main__':
    unittest.main()
