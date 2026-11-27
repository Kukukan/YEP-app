import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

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

    def activate(self, index):
        pass


class VideoImportTests(unittest.TestCase):
    def test_import_copies_video_and_uses_a_unique_name_on_collision(self):
        window = MainWindow.__new__(MainWindow)
        window.current_video_path = None
        window.video_label = SimpleNamespace(
            config=lambda **kwargs: None,
            image=None,
        )
        window.set_status = lambda *args, **kwargs: None
        window.video_playlist = []
        window.video_library = None
        window.current_video_index = None
        window.video_listbox = FakeListbox()
        window.video_controller = SimpleNamespace(
            is_playing=False,
            is_paused=False,
        )
        window._video_starting = False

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
