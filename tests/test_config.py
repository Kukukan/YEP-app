import os
import tempfile
import unittest
from unittest.mock import patch

from config import ensure_media_directories, resolve_app_data_dir
from domain import SESSIONS


class MediaDirectoryTests(unittest.TestCase):
    def test_creates_the_complete_media_tree_idempotently(self):
        with tempfile.TemporaryDirectory() as folder:
            media_path = os.path.join(folder, "media")
            with patch("config.MEDIA_DIR", media_path):
                ensure_media_directories(SESSIONS.keys())
                ensure_media_directories(SESSIONS.keys())

            expected_directories = [
                media_path,
                os.path.join(media_path, "music"),
                os.path.join(media_path, "videos"),
            ] + [
                os.path.join(media_path, "music", session_key)
                for session_key in SESSIONS
            ]
            for directory in expected_directories:
                with self.subTest(directory=directory):
                    self.assertTrue(os.path.isdir(directory))

    def test_prefers_media_next_to_the_application_when_it_exists(self):
        with tempfile.TemporaryDirectory() as folder:
            application_directory = os.path.join(folder, "application")
            working_directory = os.path.join(folder, "working")
            os.makedirs(os.path.join(application_directory, "media", "videos"))
            os.makedirs(os.path.join(working_directory, "media", "videos"))
            with open(
                os.path.join(application_directory, "media", "videos", "clip.mp4"),
                "wb",
            ) as media:
                media.write(b"video")
            with open(
                os.path.join(working_directory, "media", "videos", "other.mp4"),
                "wb",
            ) as media:
                media.write(b"video")

            self.assertEqual(
                resolve_app_data_dir(application_directory, working_directory),
                application_directory,
            )

    def test_uses_existing_working_directory_media_as_legacy_fallback(self):
        with tempfile.TemporaryDirectory() as folder:
            application_directory = os.path.join(folder, "application")
            working_directory = os.path.join(folder, "working")
            video_directory = os.path.join(
                working_directory,
                "media",
                "videos",
            )
            os.makedirs(video_directory)
            with open(os.path.join(video_directory, "clip.mp4"), "wb") as media:
                media.write(b"video")

            self.assertEqual(
                resolve_app_data_dir(application_directory, working_directory),
                working_directory,
            )

    def test_defaults_to_the_application_directory_without_existing_media(self):
        with tempfile.TemporaryDirectory() as folder:
            application_directory = os.path.join(folder, "application")
            working_directory = os.path.join(folder, "working")

            self.assertEqual(
                resolve_app_data_dir(application_directory, working_directory),
                application_directory,
            )


if __name__ == "__main__":
    unittest.main()
