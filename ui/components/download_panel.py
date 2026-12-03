"""Download actions and progress display."""

import tkinter as tk
from tkinter import ttk


class DownloadPanel(tk.Frame):
    def __init__(
        self,
        parent,
        on_download_session,
        on_replace_track,
        on_download_all,
    ):
        super().__init__(parent, bg="#1E293B")
        tk.Label(
            self,
            text="⬇  TẢI NHẠC (15-30 phút/session)",
            font=("Segoe UI", 10, "bold"),
            bg="#1E293B",
            fg="white",
            anchor="w",
        ).pack(fill="x")
        self.download_session_btn = tk.Button(
            self,
            text="⬇ Tải nhạc Session này",
            font=("Segoe UI", 9, "bold"),
            bg="#8B5CF6",
            fg="white",
            relief="flat",
            pady=6,
            command=on_download_session,
        )
        self.download_session_btn.pack(fill="x", pady=3)
        self.replace_track_btn = tk.Button(
            self,
            text="📂 Thay bằng file nhạc có sẵn",
            font=("Segoe UI", 9, "bold"),
            bg="#6D28D9",
            fg="white",
            relief="flat",
            pady=6,
            command=on_replace_track,
        )
        self.replace_track_btn.pack(fill="x", pady=3)
        self.download_all_btn = tk.Button(
            self,
            text="⬇ Tải TẤT CẢ 6 Session",
            font=("Segoe UI", 9, "bold"),
            bg="#7C3AED",
            fg="white",
            relief="flat",
            pady=6,
            command=on_download_all,
        )
        self.download_all_btn.pack(fill="x", pady=3)
        self.download_progress = ttk.Progressbar(
            self,
            mode="indeterminate",
        )
        self.download_progress.pack(fill="x", pady=4)
        self.download_label = tk.Label(
            self,
            text="Sẵn sàng tải online; media đã tải phát được offline",
            font=("Segoe UI", 8),
            bg="#1E293B",
            fg="#94A3B8",
            justify="left",
            anchor="w",
        )
        self.download_label.pack(fill="x")
