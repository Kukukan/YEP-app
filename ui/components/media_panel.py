"""Music playlist and video preview controls."""

import tkinter as tk


class MediaPanel(tk.Frame):
    def __init__(
        self,
        parent,
        on_track_select,
        on_video_select,
        on_section_select,
        on_import_video,
        on_video_toggle,
        on_previous_video,
        on_next_video,
        on_stop_video,
        on_video_replay_toggle,
    ):
        super().__init__(parent, bg="#1E293B")
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=2, minsize=90)
        self.grid_rowconfigure(2, weight=5, minsize=300)

        self.session_title = tk.Label(
            self,
            text="",
            font=("Segoe UI", 13, "bold"),
            bg="#1E293B",
            fg="white",
            anchor="w",
        )
        self.session_title.grid(
            row=0,
            column=0,
            sticky="ew",
            padx=12,
            pady=(10, 5),
        )
        self.track_listbox = tk.Listbox(
            self,
            font=("Segoe UI", 11),
            bg="#0F172A",
            fg="white",
            selectbackground="#3B82F6",
            selectforeground="white",
            relief="flat",
            height=7,
            activestyle="none",
        )
        self.track_listbox.grid(
            row=1,
            column=0,
            sticky="nsew",
            padx=12,
            pady=(0, 8),
        )
        self.track_listbox.bind("<<ListboxSelect>>", on_track_select)
        self.track_listbox.bind(
            "<FocusIn>",
            lambda _event: on_section_select("music"),
            add="+",
        )
        self.track_listbox.bind(
            "<Button-1>",
            lambda _event: on_section_select("music"),
            add="+",
        )

        video_box = tk.Frame(self, bg="#0F172A")
        video_box.grid(
            row=2,
            column=0,
            sticky="nsew",
            padx=12,
            pady=(0, 12),
        )
        video_box.grid_columnconfigure(0, weight=1)
        video_box.grid_rowconfigure(1, weight=9, minsize=180)
        video_box.grid_rowconfigure(2, weight=2, minsize=55)
        tk.Label(
            video_box,
            text="🎬  VIDEO NỀN",
            font=("Segoe UI", 10, "bold"),
            bg="#0F172A",
            fg="white",
            anchor="w",
        ).grid(row=0, column=0, sticky="ew", padx=8, pady=6)
        self.video_preview_host = tk.Frame(video_box, bg="black")
        self.video_preview_host.grid(
            row=1,
            column=0,
            sticky="nsew",
            padx=8,
            pady=(0, 8),
        )
        self.video_preview_host.grid_rowconfigure(0, weight=1)
        self.video_preview_host.grid_columnconfigure(0, weight=1)
        self.video_preview_host.bind(
            "<Button-1>",
            lambda _event: on_section_select("video"),
            add="+",
        )
        self.video_label = tk.Label(
            self.video_preview_host,
            text="",
            font=("Segoe UI", 10),
            bg="black",
            fg="#64748B",
        )
        self.video_label.grid(row=0, column=0, sticky="nsew")
        self.video_label.bind(
            "<Button-1>",
            lambda _event: on_section_select("video"),
            add="+",
        )
        self.video_listbox = tk.Listbox(
            video_box,
            font=("Segoe UI", 9),
            bg="#0F172A",
            fg="white",
            selectbackground="#3B82F6",
            selectforeground="white",
            relief="flat",
            height=3,
            activestyle="none",
        )
        self.video_listbox.grid(
            row=2,
            column=0,
            sticky="nsew",
            padx=8,
            pady=(0, 6),
        )
        self.video_listbox.bind("<<ListboxSelect>>", on_video_select)
        self.video_listbox.bind(
            "<FocusIn>",
            lambda _event: on_section_select("video"),
            add="+",
        )
        self.video_listbox.bind(
            "<Button-1>",
            lambda _event: on_section_select("video"),
            add="+",
        )

        video_buttons = tk.Frame(video_box, bg="#0F172A")
        video_buttons.grid(
            row=3,
            column=0,
            sticky="ew",
            padx=8,
            pady=(0, 6),
        )
        for column in range(6):
            video_buttons.grid_columnconfigure(
                column,
                weight=1,
                uniform="video-button",
            )
        self.video_import_btn = tk.Button(
            video_buttons,
            text="📥 Import Video",
            bg="#2563EB",
            fg="white",
            font=("Segoe UI", 9, "bold"),
            relief="flat",
            padx=10,
            pady=6,
            command=on_import_video,
        )
        self.video_import_btn.grid(
            row=0,
            column=0,
            columnspan=3,
            sticky="ew",
            padx=(0, 3),
            pady=2,
        )
        self.video_toggle_btn = tk.Button(
            video_buttons,
            text="▶ Phát Video",
            bg="#22C55E",
            fg="white",
            font=("Segoe UI", 9, "bold"),
            relief="flat",
            padx=12,
            pady=6,
            command=on_video_toggle,
        )
        self.video_toggle_btn.grid(
            row=0,
            column=3,
            columnspan=3,
            sticky="ew",
            padx=(3, 0),
            pady=2,
        )
        tk.Button(
            video_buttons,
            text="⏮ Trước",
            bg="#334155",
            fg="white",
            font=("Segoe UI", 9, "bold"),
            relief="flat",
            pady=6,
            command=on_previous_video,
        ).grid(
            row=1,
            column=0,
            columnspan=2,
            sticky="ew",
            padx=(0, 3),
            pady=2,
        )
        tk.Button(
            video_buttons,
            text="⏭ Kế tiếp",
            bg="#334155",
            fg="white",
            font=("Segoe UI", 9, "bold"),
            relief="flat",
            pady=6,
            command=on_next_video,
        ).grid(
            row=1,
            column=2,
            columnspan=2,
            sticky="ew",
            padx=3,
            pady=2,
        )
        tk.Button(
            video_buttons,
            text="⏹ Dừng Video",
            bg="#DC2626",
            fg="white",
            font=("Segoe UI", 9, "bold"),
            relief="flat",
            pady=6,
            command=on_stop_video,
        ).grid(
            row=1,
            column=4,
            columnspan=2,
            sticky="ew",
            padx=(3, 0),
            pady=2,
        )
        self.video_replay_btn = tk.Button(
            video_buttons,
            text="🔁 Lặp Video: Tắt",
            bg="#334155",
            fg="white",
            font=("Segoe UI", 9, "bold"),
            relief="flat",
            pady=6,
            command=on_video_replay_toggle,
        )
        self.video_replay_btn.grid(
            row=2,
            column=0,
            columnspan=6,
            sticky="ew",
            pady=(2, 0),
        )
