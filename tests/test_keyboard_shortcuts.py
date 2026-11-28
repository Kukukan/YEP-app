import unittest
from types import SimpleNamespace

from ui.main_window import MainWindow


class FakeWidget:
    def __init__(self, children=()):
        self.children = list(children)
        self.bindings = {}

    def bind(self, key, callback):
        self.bindings[key] = callback

    def winfo_children(self):
        return self.children


class KeyboardShortcutTests(unittest.TestCase):
    def setUp(self):
        self.track_listbox = FakeWidget()
        self.video_listbox = FakeWidget()
        self.volume_slider = FakeWidget()
        self.root = FakeWidget(
            [self.track_listbox, self.video_listbox, self.volume_slider]
        )
        self.window = MainWindow.__new__(MainWindow)
        self.window.root = self.root
        self.window.track_listbox = self.track_listbox
        self.window.video_listbox = self.video_listbox
        self.window.volume_slider = self.volume_slider
        self.calls = []
        self.window.change_volume = lambda delta: self.calls.append(
            ("volume", delta)
        )
        self.window.toggle_play = lambda: self.calls.append(("play",))
        self.window.stop_music = lambda: self.calls.append(("stop-music",))
        self.window.stop_video = lambda: self.calls.append(("stop-video",))
        self.window.mute_toggle = lambda: self.calls.append(("mute",))
        self.window.switch_session = lambda key: self.calls.append(
            ("session", key)
        )
        self.window.next_track = lambda: self.calls.append(("next-track",))
        self.window.prev_track = lambda: self.calls.append(("prev-track",))
        self.window.bind_keys()

    def test_arrow_keys_have_one_unambiguous_action_even_on_controls(self):
        bindings = (
            ("<Left>", ("prev-track",)),
            ("<Right>", ("next-track",)),
            ("<Up>", ("volume", 5)),
            ("<Down>", ("volume", -5)),
        )

        for widget in (
            self.track_listbox,
            self.video_listbox,
            self.volume_slider,
        ):
            event = SimpleNamespace(widget=widget)
            for key, expected_call in bindings:
                with self.subTest(widget=widget, key=key):
                    self.calls.clear()
                    callback = widget.bindings[key]
                    self.assertEqual(callback(event), "break")
                    self.assertEqual(self.calls, [expected_call])
        for key, expected_call in bindings:
            with self.subTest(widget="root", key=key):
                self.calls.clear()
                callback = self.root.bindings[key]
                self.assertEqual(
                    callback(SimpleNamespace(widget=self.root)),
                    "break",
                )
                self.assertEqual(self.calls, [expected_call])

    def test_shortcut_aliases_and_session_keys_do_not_overlap(self):
        expectations = {
            "<plus>": ("volume", 5),
            "<KP_Add>": ("volume", 5),
            "<minus>": ("volume", -5),
            "<KP_Subtract>": ("volume", -5),
            "<space>": ("play",),
            "<s>": ("stop-music",),
            "<S>": ("stop-music",),
            "<Escape>": ("stop-video",),
            "<m>": ("mute",),
            "<M>": ("mute",),
            "1": ("session", "khai_mac"),
            "2": ("session", "trao_thuong"),
            "3": ("session", "game1"),
            "4": ("session", "game2"),
            "5": ("session", "quay_thuong"),
            "6": ("session", "khai_tiec"),
        }

        for key, expected_call in expectations.items():
            with self.subTest(key=key):
                self.calls.clear()
                callback = self.root.bindings[key]
                self.assertEqual(callback(SimpleNamespace(widget=self.root)), "break")
                self.assertEqual(self.calls, [expected_call])

        self.assertNotIn("<F11>", self.root.bindings)
        self.assertNotIn("<F12>", self.root.bindings)
        self.calls.clear()
        self.assertEqual(
            self.track_listbox.bindings["<space>"](
                SimpleNamespace(widget=self.track_listbox)
            ),
            "break",
        )
        self.assertEqual(self.calls, [("play",)])


if __name__ == "__main__":
    unittest.main()
