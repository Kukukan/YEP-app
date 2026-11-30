import os
import tempfile
import time
import unittest
from unittest.mock import patch
from types import SimpleNamespace

from domain import SESSIONS
from services.music_library import MusicLibrary, map_session_playlist


class MusicLibraryReplacementTests(unittest.TestCase):
    def test_reads_duration_from_untagged_falsey_mutagen_file(self):
        class UntaggedAudio:
            info = SimpleNamespace(length=266.37)

            def __bool__(self):
                return False

        with patch(
            "services.music_library.MutagenFile",
            return_value=UntaggedAudio(),
        ):
            from services.music_library import get_audio_duration

            self.assertEqual(get_audio_duration("downloaded.mp3"), 266.37)

    def test_scan_maps_all_valid_files_including_multiple_options_for_one_track(self):
        tracks = SESSIONS["game1"]["tracks"]
        with tempfile.TemporaryDirectory() as root:
            music_root = os.path.join(root, "media", "music")
            session_folder = os.path.join(music_root, "game1")
            os.makedirs(session_folder)
            names = (
                "01_auto_Energetic Quiz Show Alpha.mp3",
                "01_auto_Energetic Quiz Show Beta.mp3",
                "02_auto_Upbeat Game Show Gamma.mp3",
            )
            for name in names:
                with open(os.path.join(session_folder, name), "wb") as audio:
                    audio.write(name.encode("utf-8"))

            with patch(
                "services.music_library.get_audio_duration",
                return_value=240,
            ):
                playlist = map_session_playlist(session_folder, tracks)
                files, durations = MusicLibrary(music_root).scan(
                    {"game1": {"tracks": tracks}}
                )

        self.assertEqual([os.path.basename(path) for path in playlist], list(names))
        self.assertEqual([os.path.basename(path) for path in files["game1"]], list(names))
        self.assertEqual(durations["game1"], [240, 240, 240])

    def test_imported_manual_file_replaces_slot_and_preserves_old_file(self):
        tracks = SESSIONS["game1"]["tracks"]
        with tempfile.TemporaryDirectory() as root:
            music_root = os.path.join(root, "media", "music")
            source = os.path.join(root, "My chosen celebration.mp3")
            with open(source, "wb") as file:
                file.write(b"chosen music")

            session_folder = os.path.join(music_root, "game1")
            os.makedirs(session_folder)
            old_path = os.path.join(session_folder, "01_Quiz Show old.mp3")
            with open(old_path, "wb") as file:
                file.write(b"old music")
            future = time.time() + 3600
            os.utime(old_path, (future, future))

            library = MusicLibrary(music_root)
            with patch(
                "services.music_library.get_audio_duration",
                return_value=240,
            ):
                replacement = library.replace_track_file(
                    "game1",
                    0,
                    source,
                    tracks,
                )
                files, _ = library.scan(
                    {"game1": {"tracks": tracks}}
                )

            with open(replacement, "rb") as file:
                self.assertEqual(file.read(), b"chosen music")
            with open(old_path, "rb") as file:
                self.assertEqual(file.read(), b"old music")
            self.assertEqual(files["game1"][0], replacement)
            self.assertIn("manual_My chosen celebration", replacement)

    def test_rejects_replacement_outside_track_duration(self):
        tracks = SESSIONS["game1"]["tracks"]
        with tempfile.TemporaryDirectory() as root:
            music_root = os.path.join(root, "media", "music")
            source = os.path.join(root, "too-short.mp3")
            with open(source, "wb") as file:
                file.write(b"not actually audio")
            library = MusicLibrary(music_root)

            with patch(
                "services.music_library.get_audio_duration",
                return_value=120,
            ):
                with self.assertRaisesRegex(ValueError, "File phải dài"):
                    library.replace_track_file("game1", 0, source, tracks)

            self.assertEqual(os.listdir(os.path.join(music_root, "game1")), [])

    def test_replacement_respects_the_session_30_minute_limit(self):
        tracks = SESSIONS["game1"]["tracks"]
        with tempfile.TemporaryDirectory() as root:
            music_root = os.path.join(root, "media", "music")
            source = os.path.join(root, "six-minute-track.mp3")
            with open(source, "wb") as file:
                file.write(b"selected music")

            session_folder = os.path.join(music_root, "game1")
            os.makedirs(session_folder)
            for index in range(1, len(tracks)):
                path = os.path.join(session_folder, f"{index + 1:02d}_Quiz track.mp3")
                with open(path, "wb") as file:
                    file.write(b"existing music")

            def duration(path):
                return 330 if path == source else 300

            library = MusicLibrary(music_root)
            with patch(
                "services.music_library.get_audio_duration",
                side_effect=duration,
            ):
                with self.assertRaisesRegex(ValueError, "không quá 30 phút"):
                    library.replace_track_file("game1", 0, source, tracks)

            self.assertEqual(
                len(os.listdir(session_folder)),
                len(tracks) - 1,
            )

    def test_rejects_unsupported_audio_format(self):
        with tempfile.TemporaryDirectory() as root:
            source = os.path.join(root, "music.flac")
            with open(source, "wb") as file:
                file.write(b"unsupported")
            library = MusicLibrary(os.path.join(root, "media", "music"))

            with self.assertRaisesRegex(ValueError, "MP3 hoặc WAV"):
                library.replace_track_file(
                    "game1",
                    0,
                    source,
                    SESSIONS["game1"]["tracks"],
                )


if __name__ == "__main__":
    unittest.main()
