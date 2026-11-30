import unittest
from types import SimpleNamespace
from unittest.mock import patch

from domain import SESSIONS
from ui.main_window import MainWindow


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
        self.window.visible_track_indices = [1, 4]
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
        self.window.playback_controller = SimpleNamespace(is_active=False)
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
        self.window.visible_track_indices = []
        self.window.track_listbox = FakeListbox()

        self.window.next_track()
        self.window.prev_track()

        self.assertEqual(self.window.current_track_idx, 1)
        self.assertEqual(self.window.track_listbox.curselection(), ())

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
        self.window.visible_track_indices = list(range(8))
        self.window.current_track_idx = 6
        self.window.track_listbox = FakeListbox((6,))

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
