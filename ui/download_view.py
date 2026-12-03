"""Present download-controller events in the download panel."""

from tkinter import messagebox
from typing import Callable, Dict, List, Optional, Tuple

from controllers.download_controller import DownloadView
from domain import DownloadResult, Session, session_duration_seconds

LibraryState = Tuple[
    Dict[str, List[Optional[str]]],
    Dict[str, List[Optional[float]]],
]


class DownloadPanelView:
    def __init__(
        self,
        download_label,
        download_progress,
        sessions: Dict[str, Session],
        library_state_provider: Callable[[], LibraryState],
        on_library_updated: Callable[[], None],
        set_status: Callable[[str, str], None],
    ):
        self.download_label = download_label
        self.download_progress = download_progress
        self.sessions = sessions
        self.library_state_provider = library_state_provider
        self.on_library_updated_callback = on_library_updated
        self.set_status = set_status

    def show_missing_downloader(self) -> None:
        messagebox.showwarning("Thiếu yt-dlp", "Chạy: pip install yt-dlp")

    def show_missing_ffmpeg(self) -> None:
        self.download_label.config(text="Chưa tìm thấy ffmpeg để chuyển đổi MP3.")
        messagebox.showwarning(
            "Chưa có ffmpeg",
            "Không tìm thấy ffmpeg để chuyển đổi MP3.\n"
            "Hãy cài lại ứng dụng hoặc cài ffmpeg rồi thử lại.",
        )

    def on_download_started(self) -> None:
        self.download_progress.start(10)

    def on_session_started(self, session: Session) -> None:
        self.set_status(f"Đang tải: {session['short']}...", "#8B5CF6")

    def on_download_progress(self, message: str) -> None:
        self.download_label.config(text=message)

    def on_library_updated(self) -> None:
        self.on_library_updated_callback()

    def on_session_downloaded(
        self,
        key: str,
        result: DownloadResult,
        show_popup: bool,
    ) -> None:
        files, durations = self.library_state_provider()
        configured_total = len(self.sessions[key]["tracks"])
        playlist_total = len(files[key])
        minutes = session_duration_seconds(durations[key]) / 60
        failed_count = len(result.failed_tracks)

        if not failed_count:
            self.download_label.config(
                text=f"✓ Playlist có {playlist_total} bài • {minutes:.1f}/30 phút"
            )
            self.set_status(f"Tải xong • {minutes:.1f} phút nhạc", "#22C55E")
            if show_popup:
                messagebox.showinfo(
                    "Xong!",
                    f"Playlist hiện có {playlist_total} bài, "
                    f"tổng {minutes:.1f} phút: {self.sessions[key]['name']}",
                )
            return

        if result.successful_tracks:
            self.download_label.config(
                text=f"Playlist có {playlist_total} bài • "
                f"{minutes:.1f} phút • {failed_count} lỗi"
            )
            self.set_status(
                f"Đã tải {minutes:.1f} phút • bấm Tải lại để thử bài lỗi",
                "#F59E0B",
            )
            if show_popup:
                messagebox.showwarning(
                    "Tải chưa đủ",
                    f"Hiện có {minutes:.1f} phút nhạc, tải được "
                    f"{result.successful_tracks} bài trong lần xử lý này; "
                    f"baseline có {configured_total} chủ đề.\n"
                    f"Chưa tải được: {', '.join(result.failed_tracks)}\n\n"
                    "Hãy bấm Tải lại, hoặc kiểm tra mạng / cập nhật yt-dlp: "
                    "pip install -U yt-dlp",
                )
            return

        error_text = (
            result.last_error
            or (result.errors[-1] if result.errors else "")
            or "Không rõ lỗi - YouTube có thể đang chặn yt-dlp"
        )
        self.download_label.config(
            text=f"Không tải được bài nào. Lỗi: {error_text[:100]}"
        )
        self.set_status("Không tải được - xem lỗi bên dưới", "#EF4444")
        if show_popup:
            messagebox.showerror(
                "Không tải được nhạc",
                f"Không tải được bài nào trong session "
                f"{self.sessions[key]['name']}.\n\n"
                f"Lỗi: {error_text}\n\n"
                "Cách sửa nhanh:\n"
                "1. Chạy: pip install -U yt-dlp\n"
                "2. Chạy lại fix.bat để cài ffmpeg mới nhất\n"
                "3. Kiểm tra mạng / thử lại sau 1-2 phút",
            )

    def on_all_sessions_downloaded(self) -> None:
        _, durations = self.library_state_provider()
        incomplete = []
        for key, session in self.sessions.items():
            duration = session_duration_seconds(durations[key])
            if not 15 * 60 <= duration <= 30 * 60:
                incomplete.append(f"{session['short']}: {duration / 60:.1f} phút")

        if incomplete:
            message = "Một số session chưa đạt 15-30 phút:\n" + "\n".join(incomplete)
            messagebox.showwarning("Tải chưa đủ", message)
        else:
            messagebox.showinfo(
                "Xong!",
                "Tất cả session đã có 15-30 phút nhạc.",
            )

    def on_download_failed(self, error: Exception) -> None:
        self.set_status("Không tải được - xem lỗi bên dưới", "#EF4444")
        self.download_label.config(text=f"Lỗi tải nhạc: {str(error)[:100]}")
        messagebox.showerror("Lỗi tải nhạc", str(error))

    def on_download_finished(self) -> None:
        self.download_progress.stop()
