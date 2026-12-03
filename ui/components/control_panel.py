"""Playback, volume and download controls."""

import tkinter as tk

from ui.components.download_panel import DownloadPanel


class ControlPanel(tk.Frame):
    def __init__(
        self,
        parent,
        initial_status,
        on_previous_track,
        on_toggle_play,
        on_next_track,
        on_stop_music,
        on_playlist_replay,
        on_volume_change,
        on_volume_delta,
        on_mute_toggle,
        on_download_session,
        on_replace_track,
        on_download_all,
    ):
        super().__init__(parent, bg="#1E293B")
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(5, weight=1)
        tk.Label(
            self,
            text="🎛️  ĐIỀU KHIỂN",
            font=("Segoe UI", 12, "bold"),
            bg="#1E293B",
            fg="white",
        ).grid(row=0, column=0, pady=(12, 6))
        self.now_playing = tk.Label(
            self,
            text=initial_status,
            font=("Segoe UI", 10),
            bg="#1E293B",
            fg="#FDE68A",
            justify="center",
        )
        self.now_playing.grid(
            row=1,
            column=0,
            sticky="ew",
            padx=12,
            pady=4,
        )

        transport = tk.Frame(self, bg="#1E293B")
        transport.grid(row=2, column=0, pady=8)
        tk.Button(
            transport,
            text="⏮",
            font=("Segoe UI", 16),
            bg="#334155",
            fg="white",
            width=3,
            relief="flat",
            command=on_previous_track,
        ).grid(row=0, column=0, padx=4)
        self.play_btn = tk.Button(
            transport,
            text="▶ PHÁT NHẠC",
            font=("Segoe UI", 11, "bold"),
            bg="#22C55E",
            fg="white",
            width=14,
            relief="flat",
            command=on_toggle_play,
        )
        self.play_btn.grid(row=0, column=1, padx=4)
        tk.Button(
            transport,
            text="⏭",
            font=("Segoe UI", 16),
            bg="#334155",
            fg="white",
            width=3,
            relief="flat",
            command=on_next_track,
        ).grid(row=0, column=2, padx=4)

        secondary_controls = tk.Frame(self, bg="#1E293B")
        secondary_controls.grid(row=3, column=0, pady=2)
        tk.Button(
            secondary_controls,
            text="⏹ DỪNG NHẠC",
            font=("Segoe UI", 9, "bold"),
            bg="#EF4444",
            fg="white",
            width=12,
            relief="flat",
            command=on_stop_music,
        ).pack(side="left", padx=4)
        self.playlist_replay_btn = tk.Button(
            secondary_controls,
            text="🔁 Lặp Playlist: Tắt",
            font=("Segoe UI", 9, "bold"),
            bg="#475569",
            fg="white",
            relief="flat",
            command=on_playlist_replay,
        )
        self.playlist_replay_btn.pack(side="left", padx=4)

        volume_box = tk.Frame(
            self,
            bg="#0F172A",
            highlightthickness=1,
            highlightbackground="#334155",
        )
        volume_box.grid(
            row=4,
            column=0,
            sticky="ew",
            padx=12,
            pady=(10, 5),
        )
        self.volume_title_label = tk.Label(
            volume_box,
            text="🔊  ÂM LƯỢNG NHẠC",
            font=("Segoe UI", 10, "bold"),
            bg="#0F172A",
            fg="white",
        )
        self.volume_title_label.pack(pady=(10, 2))
        self.volume_label = tk.Label(
            volume_box,
            text="50%",
            font=("Segoe UI", 28, "bold"),
            bg="#0F172A",
            fg="#22C55E",
        )
        self.volume_label.pack()
        self.volume_slider = tk.Scale(
            volume_box,
            from_=0,
            to=100,
            orient="horizontal",
            bg="#0F172A",
            fg="white",
            troughcolor="#334155",
            highlightthickness=0,
            resolution=5,
            command=on_volume_change,
        )
        self.volume_slider.pack(fill="x", padx=10, pady=4)
        volume_buttons = tk.Frame(volume_box, bg="#0F172A")
        volume_buttons.pack(pady=(0, 10))
        tk.Button(
            volume_buttons,
            text="− 5%",
            font=("Segoe UI", 10, "bold"),
            bg="#334155",
            fg="white",
            width=10,
            relief="flat",
            command=lambda: on_volume_delta(-5),
        ).pack(side="left", padx=4)
        tk.Button(
            volume_buttons,
            text="+ 5%",
            font=("Segoe UI", 10, "bold"),
            bg="#3B82F6",
            fg="white",
            width=10,
            relief="flat",
            command=lambda: on_volume_delta(5),
        ).pack(side="left", padx=4)
        tk.Button(
            volume_box,
            text="🔇 Tắt tiếng (M)",
            bg="#475569",
            fg="white",
            font=("Segoe UI", 8),
            relief="flat",
            command=on_mute_toggle,
        ).pack(pady=(0, 10))

        self.download_panel = DownloadPanel(
            self,
            on_download_session,
            on_replace_track,
            on_download_all,
        )
        self.download_panel.grid(
            row=5,
            column=0,
            sticky="new",
            padx=12,
            pady=7,
        )
