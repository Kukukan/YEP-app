import os
import tempfile
import unittest

from services.video_library import VideoLibrary


class VideoLibraryTests(unittest.TestCase):
    def test_listing_creates_an_empty_video_directory(self):
        with tempfile.TemporaryDirectory() as folder:
            library = VideoLibrary(os.path.join(folder, "videos"))

            self.assertEqual(library.list_videos(), [])
            self.assertTrue(os.path.isdir(library.video_root))

    def test_lists_video_files_in_case_insensitive_order(self):
        with tempfile.TemporaryDirectory() as folder:
            library = VideoLibrary(os.path.join(folder, "videos"))
            os.makedirs(library.video_root)
            for name in ("zeta.MP4", "Alpha.mkv", "notes.txt"):
                with open(os.path.join(library.video_root, name), "wb") as media:
                    media.write(b"media")
            os.mkdir(os.path.join(library.video_root, "ignored.mp4"))
            nested_folder = os.path.join(library.video_root, "clips")
            os.makedirs(nested_folder)
            with open(os.path.join(nested_folder, "nested.webm"), "wb") as media:
                media.write(b"video")

            self.assertEqual(
                library.list_videos(),
                [
                    os.path.join(library.video_root, "Alpha.mkv"),
                    os.path.join(library.video_root, "clips", "nested.webm"),
                    os.path.join(library.video_root, "zeta.MP4"),
                ],
            )

    def test_import_reports_failures_without_hiding_successes(self):
        with tempfile.TemporaryDirectory() as folder:
            source = os.path.join(folder, "source.mp4")
            with open(source, "wb") as media:
                media.write(b"video")
            library = VideoLibrary(os.path.join(folder, "videos"))

            result = library.import_files([source, os.path.join(folder, "missing.mp4")])

            self.assertEqual(
                result.imported_paths,
                [os.path.join(library.video_root, "source.mp4")],
            )
            self.assertEqual(len(result.failures), 1)
            self.assertEqual(result.failures[0].filename, "missing.mp4")
            self.assertIsInstance(result.failures[0].error, OSError)


if __name__ == "__main__":
    unittest.main()
