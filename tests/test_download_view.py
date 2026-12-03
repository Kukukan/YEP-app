import unittest
from unittest.mock import Mock, patch

from domain import DownloadResult
from ui.download_view import DownloadPanelView


class DownloadPanelViewTests(unittest.TestCase):
    def setUp(self):
        self.download_label = Mock()
        self.download_progress = Mock()
        self.set_status = Mock()
        self.sessions = {
            "opening": {
                "name": "Opening",
                "short": "OPENING",
                "tracks": [{}, {}],
            }
        }
        self.library_state = (
            {"opening": ["one.mp3", "two.mp3"]},
            {"opening": [450.0, 450.0]},
        )
        self.view = DownloadPanelView(
            self.download_label,
            self.download_progress,
            self.sessions,
            lambda: self.library_state,
            Mock(),
            self.set_status,
        )

    def test_completed_session_updates_progress_and_notifies(self):
        with patch("ui.download_view.messagebox.showinfo") as showinfo:
            self.view.on_session_downloaded(
                "opening",
                DownloadResult(2, [], "", []),
                show_popup=True,
            )

        self.download_label.config.assert_called_once_with(
            text="✓ Playlist có 2 bài • 15.0/30 phút"
        )
        self.set_status.assert_called_once_with(
            "Tải xong • 15.0 phút nhạc",
            "#22C55E",
        )
        showinfo.assert_called_once()

    def test_all_sessions_warns_when_duration_is_outside_target(self):
        self.library_state = (
            {"opening": ["one.mp3"]},
            {"opening": [60.0]},
        )
        with patch("ui.download_view.messagebox.showwarning") as showwarning:
            self.view.on_all_sessions_downloaded()

        showwarning.assert_called_once_with(
            "Tải chưa đủ",
            "Một số session chưa đạt 15-30 phút:\nOPENING: 1.0 phút",
        )


if __name__ == "__main__":
    unittest.main()
