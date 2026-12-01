import os
import queue
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from services.media_library_watcher import MediaLibraryWatcher
from services.music_library import MusicLibrary
from services.video_library import VideoLibrary
from ui.main_window import MainWindow


class FakeScheduler:
    def __init__(self):
        self.pending = {}
        self.cancelled = []
        self.next_id = 1

    def after(self, delay, callback):
        token = f"after-{self.next_id}"
        self.next_id += 1
        self.pending[token] = callback
        return token

    def after_cancel(self, token):
        self.cancelled.append(token)
        self.pending.pop(token, None)

    def run(self, token):
        callback = self.pending.pop(token)
        callback()


class MediaFingerprintTests(unittest.TestCase):
    def test_music_fingerprint_detects_add_rename_delete(self):
        with tempfile.TemporaryDirectory() as root:
            library = MusicLibrary(root)
            session = os.path.join(root, "game1")
            os.makedirs(session)
            baseline = library.fingerprint()
            first = os.path.join(session, "track.mp3")
            with open(first, "wb") as media:
                media.write(b"audio")
            added = library.fingerprint()
            renamed = os.path.join(session, "renamed.mp3")
            os.rename(first, renamed)
            after_rename = library.fingerprint()
            os.remove(renamed)
            self.assertNotEqual(baseline, added)
            self.assertNotEqual(added, after_rename)
            self.assertEqual(library.fingerprint(), baseline)

    def test_video_fingerprint_is_recursive_and_ignores_unsupported_files(self):
        with tempfile.TemporaryDirectory() as root:
            library = VideoLibrary(root)
            nested = os.path.join(root, "nested")
            os.makedirs(nested)
            with open(os.path.join(root, "notes.txt"), "wb") as item:
                item.write(b"ignored")
            with open(os.path.join(nested, "clip.MP4"), "wb") as item:
                item.write(b"video")
            fingerprint = library.fingerprint()
            self.assertEqual(len(fingerprint), 1)
            self.assertEqual(fingerprint[0][0], "nested/clip.MP4")


class MediaLibraryWatcherTests(unittest.TestCase):
    def test_only_one_poll_is_pending_and_close_cancels_it(self):
        scheduler = FakeScheduler()
        polls = []
        watcher = MediaLibraryWatcher(
            scheduler.after,
            scheduler.after_cancel,
            lambda: polls.append("poll"),
            1500,
        )
        watcher.start()
        watcher.start()
        self.assertEqual(len(scheduler.pending), 1)
        token = next(iter(scheduler.pending))
        scheduler.run(token)
        self.assertEqual(polls, ["poll"])
        self.assertEqual(len(scheduler.pending), 1)
        pending = next(iter(scheduler.pending))
        watcher.close()
        self.assertEqual(scheduler.cancelled, [pending])
        self.assertFalse(watcher.pending)


class MainWindowMediaRefreshTests(unittest.TestCase):
    def make_window(self):
        window = MainWindow.__new__(MainWindow)
        window._closed = False
        window._music_scan_generation = 0
        window._music_scan_running = False
        window._music_scan_results = queue.Queue()
        window._music_scan_callback = None
        window._media_watcher = Mock()
        window._music_fingerprint = (("game1/first.mp3", 1, 10),)
        window._video_fingerprint = (("first.mp4", 1, 10),)
        window.current_session = "game1"
        window.current_track_idx = 0
        window.local_files = {"game1": ["first.mp3", "second.mp3"]}
        window.local_durations = {"game1": [180, 200]}
        window.current_video_index = 0
        window.current_video_path = "first.mp4"
        window.video_playlist = ["first.mp4", "second.mp4"]
        window.video_replay_paths = set()
        window.video_state = "selected"
        window.playback_controller = SimpleNamespace(is_active=False)
        window.update_session_ui = Mock()
        window.stop_music = Mock()
        window.refresh_video_playlist_ui = Mock()
        return window

    def test_unchanged_fingerprints_do_not_scan_or_refresh(self):
        window = self.make_window()
        window.music_library = SimpleNamespace(
            fingerprint=Mock(return_value=window._music_fingerprint)
        )
        window.video_library = SimpleNamespace(
            fingerprint=Mock(return_value=window._video_fingerprint),
            list_videos=Mock(),
        )
        window._start_music_scan = Mock()
        window._refresh_external_videos = Mock()

        window._poll_media_libraries()

        window._start_music_scan.assert_not_called()
        window._refresh_external_videos.assert_not_called()
        window.video_library.list_videos.assert_not_called()

    def test_music_scan_preserves_path_or_uses_nearest_fallback(self):
        window = self.make_window()
        files = {"game1": ["new.mp3", "second.mp3"]}
        durations = {"game1": [190, 200]}
        window.current_track_idx = 1

        window._apply_music_scan(0, files, durations)
        self.assertEqual(window.current_track_idx, 1)
        window.update_session_ui.assert_called_once_with()

    def test_unchanged_music_scan_does_not_rebuild_session_ui(self):
        window = self.make_window()

        window._apply_music_scan(
            0,
            {"game1": ["first.mp3", "second.mp3"]},
            {"game1": [180, 200]},
            window._music_fingerprint,
        )

        window.update_session_ui.assert_not_called()

        window.update_session_ui.reset_mock()
        window.local_files = {"game1": ["new.mp3", "second.mp3"]}
        window.current_track_idx = 1
        window._apply_music_scan(
            0,
            {"game1": ["new.mp3"]},
            {"game1": [190]},
        )
        self.assertEqual(window.current_track_idx, 0)
        window.update_session_ui.assert_called_once_with()

    def test_deleted_active_music_is_stopped_and_cannot_remain_selected(self):
        window = self.make_window()
        window.playback_controller = SimpleNamespace(is_active=True)

        window._apply_music_scan(
            0,
            {"game1": ["second.mp3"]},
            {"game1": [200]},
        )

        window.stop_music.assert_called_once_with()
        self.assertEqual(window.current_track_idx, 0)
        self.assertEqual(window.get_current_filepath(), "second.mp3")

    def test_stale_music_scan_is_discarded(self):
        window = self.make_window()
        window._music_scan_generation = 2
        window._start_music_scan = Mock()

        window._apply_music_scan(
            1,
            {"game1": ["stale.mp3"]},
            {"game1": [999]},
        )

        self.assertEqual(window.local_files["game1"], ["first.mp3", "second.mp3"])
        window.update_session_ui.assert_not_called()
        window._start_music_scan.assert_called_once_with()

    def test_bootstrap_scan_starts_watcher_only_after_apply(self):
        window = self.make_window()
        window.set_status = Mock()

        window._apply_music_scan(
            0,
            {"game1": ["first.mp3"]},
            {"game1": [180]},
            (("game1/first.mp3", 2, 20),),
        )

        self.assertEqual(window._music_fingerprint, (("game1/first.mp3", 2, 20),))
        window._media_watcher.start.assert_called_once_with()

    def test_video_refresh_preserves_path_and_falls_back_when_deleted(self):
        window = self.make_window()
        window.video_library = SimpleNamespace(
            list_videos=Mock(return_value=["first.mp4", "third.mp4"])
        )

        window._refresh_external_videos()
        self.assertEqual(window.current_video_path, "first.mp4")

        window.video_library.list_videos.return_value = ["third.mp4"]
        window._refresh_external_videos()
        self.assertEqual(window.current_video_path, "third.mp4")
        self.assertEqual(window.current_video_index, 0)
        self.assertEqual(window.video_state, "selected")

    def test_deleted_video_removes_its_replay_entry(self):
        window = self.make_window()
        window.video_replay_paths = {"first.mp4", "second.mp4"}
        window.video_library = SimpleNamespace(
            list_videos=Mock(return_value=["second.mp4"])
        )

        window._refresh_external_videos()

        self.assertEqual(window.video_replay_paths, {"second.mp4"})

    def test_deleted_playing_video_keeps_current_path_until_stop(self):
        window = self.make_window()
        window.video_state = "playing"
        window.video_library = SimpleNamespace(
            list_videos=Mock(return_value=["second.mp4"])
        )

        window._refresh_external_videos()

        self.assertEqual(window.current_video_path, "first.mp4")
        self.assertEqual(window.video_playlist, ["second.mp4"])
        self.assertEqual(window.video_state, "playing")
        window.refresh_video_playlist_ui.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()