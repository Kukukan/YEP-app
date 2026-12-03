import tempfile
import threading
import unittest
from unittest.mock import Mock

from controllers.download_controller import DownloadController
from domain import DownloadResult


class FakeDownloader:
    available = True

    def __init__(self):
        self.sessions = []

    def download_session(
        self,
        session,
        output_folder,
        ffmpeg_path,
        on_track_progress=None,
    ):
        self.sessions.append((session, output_folder, ffmpeg_path))
        if on_track_progress:
            on_track_progress("working")
        return DownloadResult(1, [], "", [])


class FakeDownloadView:
    def __init__(self):
        self.finished = threading.Event()
        self.calls = []

    def show_missing_downloader(self):
        self.calls.append("missing-downloader")

    def show_missing_ffmpeg(self):
        self.calls.append("missing-ffmpeg")

    def on_download_started(self):
        self.calls.append("started")

    def on_session_started(self, session):
        self.calls.append(("session-started", session["name"]))

    def on_download_progress(self, message):
        self.calls.append(("progress", message))

    def on_library_updated(self):
        self.calls.append("library-updated")

    def on_session_downloaded(self, key, result, show_popup):
        self.calls.append(("downloaded", key, result.successful_tracks, show_popup))

    def on_all_sessions_downloaded(self):
        self.calls.append("all-downloaded")

    def on_download_failed(self, error):
        self.calls.append(("failed", str(error)))

    def on_download_finished(self):
        self.calls.append("finished")
        self.finished.set()


class DownloadControllerTests(unittest.TestCase):
    def test_button_action_runs_service_and_marshals_view_updates(self):
        downloader = FakeDownloader()
        view = FakeDownloadView()
        session = {"name": "Session", "tracks": []}

        with tempfile.TemporaryDirectory() as music_root:
            controller = DownloadController(
                lambda: downloader,
                {"session": session},
                music_root,
                lambda: "ffmpeg.exe",
                lambda delay, callback: callback(),
                view,
            )
            controller.download_session("session")

            self.assertTrue(view.finished.wait(2))

        self.assertEqual(len(downloader.sessions), 1)
        self.assertEqual(downloader.sessions[0][2], "ffmpeg.exe")
        self.assertIn(("progress", "working"), view.calls)
        self.assertIn(("downloaded", "session", 1, True), view.calls)
        self.assertFalse(controller.active)

    def test_lazy_service_is_created_once_for_multiple_downloads(self):
        downloader = FakeDownloader()
        provider = Mock(return_value=downloader)
        view = FakeDownloadView()
        session = {"name": "Session", "tracks": []}

        with tempfile.TemporaryDirectory() as music_root:
            controller = DownloadController(
                provider,
                {"session": session},
                music_root,
                lambda: "ffmpeg.exe",
                lambda delay, callback: callback(),
                view,
            )
            controller.download_session("session")
            self.assertTrue(view.finished.wait(2))
            view.finished.clear()
            controller.download_session("session")
            self.assertTrue(view.finished.wait(2))

        provider.assert_called_once_with()
        self.assertEqual(len(downloader.sessions), 2)

    def test_lazy_service_initialization_error_is_reported_clearly(self):
        view = FakeDownloadView()
        controller = DownloadController(
            Mock(side_effect=RuntimeError("yt-dlp dependency is missing")),
            {"session": {"name": "Session", "tracks": []}},
            "music",
            lambda: "ffmpeg.exe",
            lambda delay, callback: callback(),
            view,
        )

        controller.download_session("session")
        self.assertTrue(view.finished.wait(2))

        self.assertIn(("failed", "yt-dlp dependency is missing"), view.calls)
        self.assertFalse(controller.active)

if __name__ == "__main__":
    unittest.main()
