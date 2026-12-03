import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from services.media_volume_service import MediaVolumeService
from services.video_library import VideoLibrary
from ui.main_window import MainWindow


class FakeListbox:
    def __init__(self):
        self.items = []
        self.selection = ()

    def delete(self, first, last):
        self.items.clear()
        self.selection = ()

    def insert(self, index, value):
        self.items.append(value)

    def select_set(self, index):
        self.selection = (index,)

    def curselection(self):
        return self.selection

    def activate(self, index):
        pass


class VideoImportTests(unittest.TestCase):
    def test_selected_video_updates_main_window_preview_panel(self):
        window = MainWindow.__new__(MainWindow)
        window.video_playlist = [r"D:\media\first.mp4", r"D:\media\second.mp4"]
        window.current_video_index = 0
        window.current_video_path = r"D:\media\first.mp4"
        window._active_video_path = None
        window.video_replay_paths = set()
        window.video_state = "selected"
        window.video_listbox = FakeListbox()
        window.video_listbox.selection = (1,)
        window.video_label = SimpleNamespace(
            config=Mock(),
            grid=Mock(),
            grid_remove=Mock(),
            image="old-image",
        )
        window.video_toggle_btn = SimpleNamespace(config=Mock())
        window.video_replay_btn = SimpleNamespace(config=Mock())
        window.root = SimpleNamespace(after_cancel=Mock())
        window._video_generation = 0
        window._video_replay_callback = None
        window.projector_renderer = SimpleNamespace(
            is_playing=False,
            is_paused=False,
            set_volume=Mock(),
        )
        window.volume_service = MediaVolumeService(
            SimpleNamespace(available=False, set_volume=Mock()),
            window.projector_renderer,
        )
        window._updating_video_list = False

        window.on_video_select(None)

        self.assertEqual(window.current_video_index, 1)
        self.assertEqual(window.current_video_path, r"D:\media\second.mp4")
        window.video_label.config.assert_called_once_with(
            image="",
            text="Đã chọn: second.mp4",
        )
        window.video_toggle_btn.config.assert_called_once_with(
            text="▶ Phát Video",
            bg="#22C55E",
            state="normal",
        )
        self.assertIsNone(window.video_label.image)

    def test_import_copies_video_and_uses_a_unique_name_on_collision(self):
        window = MainWindow.__new__(MainWindow)
        window.current_video_path = None
        window._active_video_path = None
        window.video_state = "idle"
        window.video_label = SimpleNamespace(
            config=lambda **kwargs: None,
            grid=lambda: None,
            grid_remove=lambda: None,
            image=None,
        )
        window.video_toggle_btn = SimpleNamespace(config=lambda **kwargs: None)
        window.video_replay_btn = SimpleNamespace(config=lambda **kwargs: None)
        window.video_replay_paths = set()
        window.set_status = lambda *args, **kwargs: None
        window.video_playlist = []
        window.video_library = None
        window.current_video_index = None
        window.video_listbox = FakeListbox()
        window.projector_renderer = SimpleNamespace(
            is_playing=False,
            is_paused=False,
            set_volume=Mock(),
        )
        window.volume_service = MediaVolumeService(
            SimpleNamespace(available=False, set_volume=Mock()),
            window.projector_renderer,
        )

        with tempfile.TemporaryDirectory() as source_folder:
            with tempfile.TemporaryDirectory() as video_folder:
                window.video_library = VideoLibrary(video_folder)
                source = os.path.join(source_folder, "yep.mp4")
                with open(source, "wb") as video:
                    video.write(b"video-data")

                with patch(
                    "ui.main_window.filedialog.askopenfilenames",
                    return_value=(source,),
                ):
                    window.import_video()
                    first_import = window.current_video_path
                    window.import_video()
                    second_import = window.current_video_path
                with patch(
                    "ui.main_window.filedialog.askopenfilenames",
                    return_value=(first_import,),
                ):
                    window.import_video()

                self.assertEqual(os.path.basename(first_import), "yep.mp4")
                self.assertEqual(os.path.basename(second_import), "yep (2).mp4")
                self.assertEqual(len(window.video_playlist), 2)
                for imported_path in (first_import, second_import):
                    with open(imported_path, "rb") as video:
                        self.assertEqual(video.read(), b"video-data")


if __name__ == "__main__":
    unittest.main()
