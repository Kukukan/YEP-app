import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from services.video_renderer import VlcProjectorRenderer


class FakeEventManager:
    def __init__(self):
        self.callbacks = {}

    def event_attach(self, event_type, callback):
        self.callbacks[event_type] = callback


class FakeMedia:
    def __init__(self, path):
        self.path = path
        self.release_count = 0

    def release(self):
        self.release_count += 1


class FakePlayer:
    def __init__(self):
        self.media = None
        self.hwnd = None
        self.scale = None
        self.volume = None
        self.pause_values = []
        self.stop_count = 0
        self.release_count = 0
        self.manager = FakeEventManager()

    def set_media(self, media):
        self.media = media

    def set_hwnd(self, hwnd):
        self.hwnd = hwnd

    def video_set_scale(self, scale):
        self.scale = scale

    def audio_set_volume(self, value):
        self.volume = value
        return 0

    def event_manager(self):
        return self.manager

    def play(self):
        return 0

    def set_pause(self, value):
        self.pause_values.append(value)

    def stop(self):
        self.stop_count += 1

    def release(self):
        self.release_count += 1


class FakeRuntime:
    def __init__(self, available=True):
        self.available = available
        self.error = None if available else RuntimeError('missing runtime')
        self.vlc = SimpleNamespace(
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
        self.scheduled.append((delay, callback))


class VlcProjectorRendererTests(unittest.TestCase):
    def setUp(self):
        self.root = FakeRoot()
        self.runtime = FakeRuntime()
        self.renderer = VlcProjectorRenderer(self.root, self.runtime)

    def start_renderer(self, on_finished=None, on_error=None):
        handle = tempfile.NamedTemporaryFile(suffix='.mp4', delete=False)
        handle.close()
        self.addCleanup(lambda: os.path.exists(handle.name) and os.remove(handle.name))
        bounds = (-1920, 0, 1920, 1080)
        with patch('services.video_renderer.os.name', 'nt'), patch(
            'services.video_renderer.tk.Toplevel', FakeWindow
        ), patch('services.video_renderer.place_window_on_display') as place:
            self.renderer.start(handle.name, bounds, on_finished, on_error)
        return bounds, place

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
        for _, callback in self.root.scheduled:
            callback()

        finished.assert_called_once_with()
        failed.assert_called_once()
        self.assertRegex(str(failed.call_args.args[0]), 'libVLC')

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

    def test_source_has_no_raw_rgb_or_tk_photoimage_pipeline(self):
        source_path = os.path.join(
            os.path.dirname(os.path.dirname(__file__)),
            'services',
            'video_renderer.py',
        )
        with open(source_path, encoding='utf-8') as source_file:
            source = source_file.read()
        for forbidden in ('rgb24', 'rawvideo', 'PhotoImage', 'pygame', 'Texture'):
            self.assertNotIn(forbidden, source)


if __name__ == '__main__':
    unittest.main()
