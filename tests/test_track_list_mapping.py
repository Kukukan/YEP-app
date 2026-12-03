import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from domain import SESSIONS
from services.media_volume_service import MediaVolumeService
from ui.main_window import MainWindow
from ui.music_playlist_view import MusicPlaylistView


class FakeListbox:
    def __init__(self, selection=()):
        self.selection = selection
        self.active = None

    def curselection(self):
        return self.selection

    def select_clear(self, first, last):
        self.selection = ()

    def select_set(self, index):
        self.selection = (index,)

    def activate(self, index):
        self.active = index


class TrackListMappingTests(unittest.TestCase):
    def setUp(self):
        self.window = MainWindow.__new__(MainWindow)
        self.window.current_session = "game1"
        self.window.current_track_idx = 1
        self.window.local_files = {
            "game1": [
                None,
                "02_First downloaded.mp3",
                None,
                None,
                "05_Second downloaded.mp3",
                None,
            ]
        }
        self.window.track_listbox = FakeListbox((1,))
        self.window.music_playlist_view = MusicPlaylistView(
            None,
            {},
            self.window.track_listbox,
            SESSIONS,
        )
        self.window.music_playlist_view.visible_track_indices = [1, 4]
        self.window.playback_controller = SimpleNamespace(is_active=False)
        self.window.volume_service = MediaVolumeService(
            SimpleNamespace(available=True, set_volume=Mock(return_value=True)),
            SimpleNamespace(set_volume=Mock()),
        )
        self.window.media_playback_controller = SimpleNamespace(
            cancel_music_resume=Mock(),
        )
        self.window.now_playing = SimpleNamespace(config=lambda **kwargs: None)

    def test_selection_and_next_previous_skip_missing_track_slots(self):
        self.window.on_track_select(None)
        self.assertEqual(self.window.current_track_idx, 4)

        self.window.next_track()
        self.assertEqual(self.window.current_track_idx, 1)
        self.assertEqual(self.window.track_listbox.curselection(), (0,))

        self.window.prev_track()
        self.assertEqual(self.window.current_track_idx, 4)
        self.assertEqual(self.window.track_listbox.curselection(), (1,))

    def test_navigation_does_nothing_when_no_tracks_are_available(self):
        self.window.music_playlist_view.visible_track_indices = []
        self.window.track_listbox = FakeListbox()
        self.window.music_playlist_view.track_listbox = self.window.track_listbox

        self.window.next_track()
        self.window.prev_track()

        self.assertEqual(self.window.current_track_idx, 1)
        self.assertEqual(self.window.track_listbox.curselection(), ())

    def test_programmatic_and_same_track_selection_do_not_stop_or_update(self):
        self.window._stop_active_music = Mock()
        self.window.now_playing = SimpleNamespace(config=Mock())
        self.window.track_listbox.selection = (0,)
        self.window.current_track_idx = 1

        self.window.music_playlist_view.is_updating = True
        self.window.on_track_select(None)
        self.window.music_playlist_view.is_updating = False
        self.window.on_track_select(None)

        self.window._stop_active_music.assert_not_called()
        self.window.now_playing.config.assert_not_called()

    def test_control_wraplength_updates_only_when_panel_width_changes(self):
        self.window.now_playing = SimpleNamespace(config=Mock())
        self.window.download_label = SimpleNamespace(config=Mock())

        self.window._update_control_wraplengths(SimpleNamespace(width=420))
        self.window._update_control_wraplengths(SimpleNamespace(width=420))

        self.window.now_playing.config.assert_called_once_with(wraplength=388)
        self.window.download_label.config.assert_called_once_with(wraplength=388)

        self.window._update_control_wraplengths(SimpleNamespace(width=440))

        self.assertEqual(self.window.now_playing.config.call_count, 2)
        self.assertEqual(self.window.download_label.config.call_count, 2)

    def test_now_playing_title_is_capped_without_changing_short_titles(self):
        short_title = "Award Ceremony Fanfare"
        long_title = "Very long song title " * 20

        self.assertEqual(
            self.window._format_now_playing_title(short_title),
            short_title,
        )
        displayed_title = self.window._format_now_playing_title(long_title)
        self.assertEqual(
            len(displayed_title),
            self.window.NOW_PLAYING_TITLE_LIMIT,
        )
        self.assertTrue(displayed_title.endswith("..."))

    def test_playing_long_title_does_not_send_unbounded_text_to_controls(self):
        long_title = "Very long song title " * 20
        self.window.current_track_idx = 0
        self.window.audio_service = SimpleNamespace(available=True)
        self.window.local_durations = {"game1": [240]}
        self.window.music_volume = 60
        self.window.playback_controller.start = Mock()
        self.window.now_playing = SimpleNamespace(config=Mock())
        self.window._set_music_button = Mock()
        self.window.set_status = Mock()
        self.window._select_volume_section = Mock()

        with patch.object(self.window, "_is_video_active", return_value=False), patch.object(
            self.window,
            "get_current_filepath",
            return_value="track.mp3",
        ), patch.object(
            self.window,
            "get_track_title",
            return_value=long_title,
        ):
            self.window.play_current()

        self.window.playback_controller.start.assert_called_once_with(
            "track.mp3",
            0.6,
            240,
        )
        shown_text = self.window.now_playing.config.call_args.kwargs["text"]
        self.assertIn("...", shown_text)
        self.assertLessEqual(len(shown_text.splitlines()[0]), 100)

    def test_next_previous_wrap_across_extended_playlist(self):
        self.window.local_files = {
            "game1": [
                "01_auto_Quiz Alpha.mp3",
                "01_auto_Quiz Beta.mp3",
                "02_auto_Game Show Gamma.mp3",
                "03_auto_Electronic Delta.mp3",
                "04_auto_Competition Epsilon.mp3",
                "05_auto_Synth Zeta.mp3",
                "06_auto_Quiz Finale Eta.mp3",
                "06_auto_Quiz Finale Theta.mp3",
            ]
        }
        self.window.music_playlist_view.visible_track_indices = list(range(8))
        self.window.current_track_idx = 6
        self.window.track_listbox = FakeListbox((6,))
        self.window.music_playlist_view.track_listbox = self.window.track_listbox

        self.window.next_track()
        self.assertEqual(self.window.current_track_idx, 7)
        self.assertEqual(self.window.track_listbox.curselection(), (7,))

        self.window.next_track()
        self.assertEqual(self.window.current_track_idx, 0)
        self.assertEqual(self.window.track_listbox.curselection(), (0,))

        self.window.prev_track()
        self.assertEqual(self.window.current_track_idx, 7)
        self.assertEqual(self.window.track_listbox.curselection(), (7,))

    def test_replace_action_imports_file_for_the_selected_session_slot(self):
        calls = []
        self.window.music_library = SimpleNamespace(
            replace_track_file=lambda *args: calls.append(args)
            or "media/music/game1/05_manual_music.mp3"
        )
        self.window.scan_local_files = lambda: None
        self.window.update_session_ui = lambda: None
        self.window.set_status = lambda *args: None
        self.window.download_label = SimpleNamespace(config=lambda **kwargs: None)

        with patch(
            "ui.main_window.filedialog.askopenfilename",
            return_value="C:/music/music.mp3",
        ):
            self.window.on_track_select(None)
            self.window.replace_selected_track()

        self.assertEqual(
            calls,
            [
                (
                    "game1",
                    4,
                    "C:/music/music.mp3",
                    SESSIONS["game1"]["tracks"],
                )
            ],
        )

        self.window.current_track_idx = 0
        with patch("ui.main_window.messagebox.showwarning") as showwarning, patch(
            "ui.main_window.filedialog.askopenfilename"
        ) as file_picker:
            self.window.replace_selected_track()

        showwarning.assert_called_once()
        file_picker.assert_not_called()
        self.assertEqual(len(calls), 1)


if __name__ == "__main__":
    unittest.main()
