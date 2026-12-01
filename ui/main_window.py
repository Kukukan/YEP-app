"""Tkinter window and view adapters for YEP Music Controller."""

import os
import queue
import threading
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
from typing import Callable, Optional

from controllers.download_controller import DownloadController, DownloadResult
from controllers.playback_controller import PlaybackController
from config import MUSIC_DIR
from domain import SESSIONS, session_duration_seconds
from services.audio_service import AudioPlayer
from services.display_service import (
    get_secondary_display_geometry,
)
from services.external_audio_detector import AudioSessionDetectionError
from services.music_library import MusicLibraryPort, get_file_track_index
from services.media_library_watcher import MediaLibraryWatcher
from services.video_renderer import ProjectorRenderer
from services.video_library import VideoLibraryPort


class MainWindow:
    NOW_PLAYING_TITLE_LIMIT = 84
    VIDEO_ACTIVE_STATES = frozenset(
        ("starting", "restarting", "playing", "paused")
    )
    MEDIA_POLL_INTERVAL_MS = 1500
    EXTERNAL_AUDIO_POLL_INTERVAL_MS = 1000

    def __init__(
        self,
        root,
        audio_service: AudioPlayer,
        music_library: MusicLibraryPort,
        projector_renderer: ProjectorRenderer,
        video_library: VideoLibraryPort,
        external_audio_detector: Optional[Callable[[], bool]] = None,
    ):
        self.root = root
        self.audio_service = audio_service
        self.music_library = music_library
        self.projector_renderer = projector_renderer
        self.video_library = video_library
        self.root.title("YEP 2026 - Music Controller")
        self.root.geometry("1180x800")
        self.root.configure(bg="#0F172A")
        self.root.minsize(1024, 720)
        self.current_session = "khai_mac"
        self.current_track_idx = 0
        self.video_playlist = self.video_library.list_videos()
        self.current_video_index: Optional[int] = (
            0 if self.video_playlist else None
        )
        self.current_video_path: Optional[str] = (
            self.video_playlist[0] if self.video_playlist else None
        )
        self.video_state = "selected" if self.current_video_path else "idle"
        self.playlist_replay_enabled = False
        self.video_replay_paths = set()
        self._video_generation = 0
        self._video_replay_callback = None
        self._music_paused_for_video = False
        self._music_paused_for_external_audio = False
        self._external_audio_active = False
        self._external_audio_detector = external_audio_detector
        self._external_audio_poll_callback = None
        self.music_volume = SESSIONS[self.current_session]["default_volume"]
        self.video_volume = 50
        self._volume_section = "music"
        self._previous_music_volume = self.music_volume or 50
        self._previous_video_volume = self.video_volume or 50
        self.playback_controller = PlaybackController(
            self.audio_service,
            self.root.after,
            self._on_track_finished,
            self._on_playback_stopped_early,
            self._on_playback_error,
        )
        self.download_controller = self._create_download_controller()
        self.local_files = {}
        self.local_durations = {}
        self.visible_track_indices = []
        self._track_presentation_rows = ()
        self._updating_track_list = False
        self._closed = False
        self._music_scan_generation = 0
        self._music_scan_running = False
        self._music_scan_results = queue.Queue()
        self._music_scan_callback = None
        for key in SESSIONS:
            self.local_files[key] = []
            self.local_durations[key] = []
        self._music_fingerprint = None
        self._video_fingerprint = self.video_library.fingerprint()
        self.build_ui()
        self.bind_keys()
        self.update_session_ui()
        self._refresh_volume_ui()
        self._media_watcher = MediaLibraryWatcher(
            self.root.after,
            self.root.after_cancel,
            self._poll_media_libraries,
            self.MEDIA_POLL_INTERVAL_MS,
        )
        self.set_status("Đang quét thư viện...", "#F59E0B")
        self.root.after(0, self._start_music_scan)
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        if self._external_audio_detector is not None:
            self._external_audio_poll_callback = self.root.after(
                self.EXTERNAL_AUDIO_POLL_INTERVAL_MS,
                self._poll_external_audio,
            )

    def _create_download_controller(self):
        return DownloadController(
            self._create_downloader,
            SESSIONS,
            MUSIC_DIR,
            self._get_ffmpeg_path,
            self.root.after,
            self,
        )

    def _create_downloader(self):
        try:
            import truststore
            truststore.inject_into_ssl()
        except ImportError:
            pass
        from services.music_download_service import MusicDownloadService
        return MusicDownloadService(self.music_library)

    @staticmethod
    def _get_ffmpeg_path():
        import imageio_ffmpeg
        path = imageio_ffmpeg.get_ffmpeg_exe()
        os.environ["IMAGEIO_FFMPEG_EXE"] = path
        return path

    def build_ui(self):
        self.root.grid_rowconfigure(2, weight=1)
        self.root.grid_columnconfigure(0, weight=1)

        header = tk.Frame(self.root, bg="#0F172A")
        header.grid(row=0, column=0, sticky="ew", padx=16, pady=(10, 4))
        header.grid_columnconfigure(0, weight=1)
        tk.Label(
            header,
            text="🎉  YEAR END PARTY",
            font=("Segoe UI", 20, "bold"),
            bg="#0F172A",
            fg="white",
        ).grid(row=0, column=0, sticky="w")
        self.status_label = tk.Label(
            header,
            text="● Sẵn sàng",
            font=("Segoe UI", 10, "bold"),
            bg="#0F172A",
            fg="#22C55E",
            anchor="e",
        )
        self.status_label.grid(row=0, column=1, sticky="e", padx=(12, 0))

        sess_frame = tk.Frame(self.root, bg="#0F172A")
        sess_frame.grid(row=1, column=0, sticky="ew", padx=16, pady=4)
        for column in range(3):
            sess_frame.grid_columnconfigure(column, weight=1, uniform="session")
        self.session_buttons = {}
        keys = list(SESSIONS.keys())
        for row in range(2):
            for col in range(3):
                key = keys[row * 3 + col]
                info = SESSIONS[key]
                btn = tk.Button(
                    sess_frame,
                    text=info["name"],
                    font=("Segoe UI", 10, "bold"),
                    bg="#1E293B",
                    fg="white",
                    activebackground=info["color"],
                    relief="flat",
                    cursor="hand2",
                    height=2,
                    command=lambda k=key: self.switch_session(k),
                )
                btn.grid(row=row, column=col, sticky="nsew", padx=4, pady=3)
                self.session_buttons[key] = btn

        main = tk.Frame(self.root, bg="#0F172A")
        main.grid(row=2, column=0, sticky="nsew", padx=16, pady=5)
        main.grid_rowconfigure(0, weight=1)
        main.grid_columnconfigure(0, weight=68, uniform="main")
        main.grid_columnconfigure(1, weight=32, minsize=360, uniform="main")

        left = tk.Frame(main, bg="#1E293B")
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        left.grid_columnconfigure(0, weight=1)
        left.grid_rowconfigure(1, weight=2, minsize=90)
        left.grid_rowconfigure(2, weight=5, minsize=300)
        self.session_title = tk.Label(left, text="", font=("Segoe UI", 13, "bold"), bg="#1E293B", fg="white", anchor="w")
        self.session_title.grid(row=0, column=0, sticky="ew", padx=12, pady=(10, 5))
        self.track_listbox = tk.Listbox(left, font=("Segoe UI", 11), bg="#0F172A", fg="white", selectbackground="#3B82F6", selectforeground="white", relief="flat", height=7, activestyle="none")
        self.track_listbox.grid(row=1, column=0, sticky="nsew", padx=12, pady=(0, 8))
        self.track_listbox.bind("<<ListboxSelect>>", self.on_track_select)
        self.track_listbox.bind(
            "<FocusIn>",
            lambda _event: self._select_volume_section("music"),
            add="+",
        )
        self.track_listbox.bind(
            "<Button-1>",
            lambda _event: self._select_volume_section("music"),
            add="+",
        )
        # Chi nut PHAT moi phat - double-click chi doi bai, KHONG tu phat
        video_box = tk.Frame(left, bg="#0F172A")
        video_box.grid(row=2, column=0, sticky="nsew", padx=12, pady=(0, 12))
        video_box.grid_columnconfigure(0, weight=1)
        video_box.grid_rowconfigure(1, weight=9, minsize=180)
        video_box.grid_rowconfigure(2, weight=2, minsize=55)
        tk.Label(video_box, text="🎬  VIDEO NỀN", font=("Segoe UI", 10, "bold"), bg="#0F172A", fg="white", anchor="w").grid(row=0, column=0, sticky="ew", padx=8, pady=6)
        self.video_preview_host = tk.Frame(video_box, bg="black")
        self.video_preview_host.grid(row=1, column=0, sticky="nsew", padx=8, pady=(0, 8))
        self.video_preview_host.grid_rowconfigure(0, weight=1)
        self.video_preview_host.grid_columnconfigure(0, weight=1)
        self.video_preview_host.bind(
            "<Button-1>",
            lambda _event: self._select_volume_section("video"),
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
            lambda _event: self._select_volume_section("video"),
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
        self.video_listbox.grid(row=2, column=0, sticky="nsew", padx=8, pady=(0, 6))
        self.video_listbox.bind("<<ListboxSelect>>", self.on_video_select)
        self.video_listbox.bind(
            "<FocusIn>",
            lambda _event: self._select_volume_section("video"),
            add="+",
        )
        self.video_listbox.bind(
            "<Button-1>",
            lambda _event: self._select_volume_section("video"),
            add="+",
        )
        vbtn = tk.Frame(video_box, bg="#0F172A")
        vbtn.grid(row=3, column=0, sticky="ew", padx=8, pady=(0, 6))
        for column in range(6):
            vbtn.grid_columnconfigure(column, weight=1, uniform="video-button")
        self.video_import_btn = tk.Button(vbtn, text="📥 Import Video", bg="#2563EB", fg="white", font=("Segoe UI", 9, "bold"), relief="flat", padx=10, pady=6, command=self.import_video)
        self.video_import_btn.grid(row=0, column=0, columnspan=3, sticky="ew", padx=(0, 3), pady=2)
        self.video_toggle_btn = tk.Button(vbtn, text="▶ Phát Video", bg="#22C55E", fg="white", font=("Segoe UI", 9, "bold"), relief="flat", padx=12, pady=6, command=self.toggle_video_playback)
        self.video_toggle_btn.grid(row=0, column=3, columnspan=3, sticky="ew", padx=(3, 0), pady=2)
        tk.Button(vbtn, text="⏮ Trước", bg="#334155", fg="white", font=("Segoe UI", 9, "bold"), relief="flat", pady=6, command=self.previous_video).grid(row=1, column=0, columnspan=2, sticky="ew", padx=(0, 3), pady=2)
        tk.Button(vbtn, text="⏭ Kế tiếp", bg="#334155", fg="white", font=("Segoe UI", 9, "bold"), relief="flat", pady=6, command=self.next_video).grid(row=1, column=2, columnspan=2, sticky="ew", padx=3, pady=2)
        tk.Button(vbtn, text="⏹ Dừng Video", bg="#DC2626", fg="white", font=("Segoe UI", 9, "bold"), relief="flat", pady=6, command=self.stop_video).grid(row=1, column=4, columnspan=2, sticky="ew", padx=(3, 0), pady=2)
        self.video_replay_btn = tk.Button(
            vbtn,
            text="🔁 Lặp Video: Tắt",
            bg="#334155",
            fg="white",
            font=("Segoe UI", 9, "bold"),
            relief="flat",
            pady=6,
            command=self.toggle_video_replay,
        )
        self.video_replay_btn.grid(
            row=2,
            column=0,
            columnspan=6,
            sticky="ew",
            pady=(2, 0),
        )
        self.refresh_video_playlist_ui()
        self._present_video_state()
        right = tk.Frame(main, bg="#1E293B")
        right.grid(row=0, column=1, sticky="nsew")
        right.grid_columnconfigure(0, weight=1)
        right.grid_rowconfigure(5, weight=1)
        tk.Label(right, text="🎛️  ĐIỀU KHIỂN", font=("Segoe UI", 12, "bold"), bg="#1E293B", fg="white").grid(row=0, column=0, pady=(12, 6))
        self.now_playing = tk.Label(right, text="Chưa phát - Bấm ▶ PHÁT", font=("Segoe UI", 10), bg="#1E293B", fg="#FDE68A", justify="center")
        self.now_playing.grid(row=1, column=0, sticky="ew", padx=12, pady=4)
        ctrl = tk.Frame(right, bg="#1E293B")
        ctrl.grid(row=2, column=0, pady=8)
        tk.Button(ctrl, text="⏮", font=("Segoe UI", 16), bg="#334155", fg="white", width=3, relief="flat", command=self.prev_track).grid(row=0, column=0, padx=4)
        self.play_btn = tk.Button(ctrl, text="▶ PHÁT", font=("Segoe UI", 11, "bold"), bg="#22C55E", fg="white", width=10, relief="flat", command=self.toggle_play)
        self.play_btn.grid(row=0, column=1, padx=4)
        tk.Button(ctrl, text="⏭", font=("Segoe UI", 16), bg="#334155", fg="white", width=3, relief="flat", command=self.next_track).grid(row=0, column=2, padx=4)
        row2 = tk.Frame(right, bg="#1E293B")
        row2.grid(row=3, column=0, pady=2)
        tk.Button(
            row2,
            text="⏹ DỪNG NHẠC",
            font=("Segoe UI", 9, "bold"),
            bg="#EF4444",
            fg="white",
            width=12,
            relief="flat",
            command=self.stop_music,
        ).pack(side="left", padx=4)
        self.playlist_replay_btn = tk.Button(
            row2,
            text="🔁 Lặp Playlist: Tắt",
            font=("Segoe UI", 9, "bold"),
            bg="#475569",
            fg="white",
            relief="flat",
            command=self.toggle_playlist_replay,
        )
        self.playlist_replay_btn.pack(side="left", padx=4)
        vol_box = tk.Frame(right, bg="#0F172A", highlightthickness=1, highlightbackground="#334155")
        vol_box.grid(row=4, column=0, sticky="ew", padx=12, pady=(10, 5))
        self.volume_title_label = tk.Label(
            vol_box,
            text="🔊  ÂM LƯỢNG NHẠC",
            font=("Segoe UI", 10, "bold"),
            bg="#0F172A",
            fg="white",
        )
        self.volume_title_label.pack(pady=(10, 2))
        self.volume_label = tk.Label(vol_box, text="50%", font=("Segoe UI", 28, "bold"), bg="#0F172A", fg="#22C55E")
        self.volume_label.pack()
        self.volume_slider = tk.Scale(vol_box, from_=0, to=100, orient="horizontal", bg="#0F172A", fg="white", troughcolor="#334155", highlightthickness=0, resolution=5, command=lambda v: self.set_volume(int(float(v))))
        self.volume_slider.pack(fill="x", padx=10, pady=4)
        vbtn2 = tk.Frame(vol_box, bg="#0F172A")
        vbtn2.pack(pady=(0, 10))
        tk.Button(vbtn2, text="− 5%", font=("Segoe UI", 10, "bold"), bg="#334155", fg="white", width=10, relief="flat", command=lambda: self.change_volume(-5)).pack(side="left", padx=4)
        tk.Button(vbtn2, text="+ 5%", font=("Segoe UI", 10, "bold"), bg="#3B82F6", fg="white", width=10, relief="flat", command=lambda: self.change_volume(5)).pack(side="left", padx=4)
        tk.Button(vol_box, text="🔇 Tắt tiếng (M)", bg="#475569", fg="white", font=("Segoe UI", 8), relief="flat", command=self.mute_toggle).pack(pady=(0, 10))
        dl_box = tk.Frame(right, bg="#1E293B")
        dl_box.grid(row=5, column=0, sticky="new", padx=12, pady=7)
        tk.Label(dl_box, text="⬇  TẢI NHẠC (15-30 phút/session)", font=("Segoe UI", 10, "bold"), bg="#1E293B", fg="white", anchor="w").pack(fill="x")
        self.download_session_btn = tk.Button(dl_box, text="⬇ Tải nhạc Session này", font=("Segoe UI", 9, "bold"), bg="#8B5CF6", fg="white", relief="flat", pady=6, command=self.download_current_session)
        self.download_session_btn.pack(fill="x", pady=3)
        self.replace_track_btn = tk.Button(
            dl_box,
            text="📂 Thay bằng file nhạc có sẵn",
            font=("Segoe UI", 9, "bold"),
            bg="#6D28D9",
            fg="white",
            relief="flat",
            pady=6,
            command=self.replace_selected_track,
        )
        self.replace_track_btn.pack(fill="x", pady=3)
        self.download_all_btn = tk.Button(dl_box, text="⬇ Tải TẤT CẢ 6 Session", font=("Segoe UI", 9, "bold"), bg="#7C3AED", fg="white", relief="flat", pady=6, command=self.download_all)
        self.download_all_btn.pack(fill="x", pady=3)
        self.download_progress = ttk.Progressbar(dl_box, mode="indeterminate")
        self.download_progress.pack(fill="x", pady=4)
        self.download_label = tk.Label(dl_box, text="Sẵn sàng tải online; media đã tải phát được offline", font=("Segoe UI", 8), bg="#1E293B", fg="#94A3B8", justify="left", anchor="w")
        self.download_label.pack(fill="x")
        right.bind("<Configure>", self._update_control_wraplengths)
        footer = tk.Frame(self.root, bg="#0F172A")
        footer.grid(row=3, column=0, sticky="ew", padx=16, pady=(0, 8))
        self.footer_label = tk.Label(
            footer,
            text=(
                "← / →: Đổi bài  •  ↑ / ↓: Âm lượng ±5%  •  Space: "
                "Phát / Tạm dừng nhạc  •  S: Dừng nhạc  •  M: Tắt tiếng  •  "
                "Esc: Dừng video  •  1-6: Chọn session"
            ),
            font=("Segoe UI", 8),
            bg="#0F172A",
            fg="#64748B",
            anchor="center",
            justify="center",
        )
        self.footer_label.pack(fill="x")
        footer.bind(
            "<Configure>",
            lambda event: self.footer_label.config(
                wraplength=max(400, event.width - 8)
            ),
        )

    def _update_control_wraplengths(self, event):
        """Keep status text inside the responsive control panel."""
        wraplength = max(220, event.width - 32)
        if getattr(self, "_control_wraplength", None) == wraplength:
            return
        self._control_wraplength = wraplength
        self.now_playing.config(wraplength=wraplength)
        self.download_label.config(wraplength=wraplength)

    def bind_keys(self):
        shortcuts = {
            "<Up>": lambda: self.change_volume(5),
            "<Down>": lambda: self.change_volume(-5),
            "<plus>": lambda: self.change_volume(5),
            "<KP_Add>": lambda: self.change_volume(5),
            "<minus>": lambda: self.change_volume(-5),
            "<KP_Subtract>": lambda: self.change_volume(-5),
            "<space>": self.toggle_play,
            "<s>": self.stop_music,
            "<S>": self.stop_music,
            "<Escape>": self.stop_video,
            "<m>": self.mute_toggle,
            "<M>": self.mute_toggle,
            "1": lambda: self.switch_session("khai_mac"),
            "2": lambda: self.switch_session("trao_thuong"),
            "3": lambda: self.switch_session("game1"),
            "4": lambda: self.switch_session("game2"),
            "5": lambda: self.switch_session("quay_thuong"),
            "6": lambda: self.switch_session("khai_tiec"),
            "<Right>": self.next_track,
            "<Left>": self.prev_track,
        }
        for key, action in shortcuts.items():
            handler = (
                self._on_space_key
                if key == "<space>"
                else lambda event, callback=action: self._run_shortcut(callback)
            )
            self.root.bind(key, handler)

        for widget in self._iter_widgets(self.root):
            widget.bind("<space>", self._on_space_key)

        for widget in (
            self.track_listbox,
            self.video_listbox,
            self.volume_slider,
        ):
            self._bind_arrow_shortcuts(widget)

    def _bind_arrow_shortcuts(self, widget):
        arrow_actions = {
            "<Up>": lambda: self.change_volume(5),
            "<Down>": lambda: self.change_volume(-5),
            "<Left>": self.prev_track,
            "<Right>": self.next_track,
        }
        for key, action in arrow_actions.items():
            widget.bind(
                key,
                lambda event, callback=action: self._run_shortcut(callback),
            )

    @staticmethod
    def _iter_widgets(widget):
        for child in widget.winfo_children():
            yield child
            yield from MainWindow._iter_widgets(child)

    @staticmethod
    def _run_shortcut(action):
        action()
        return "break"

    def _on_space_key(self, event):
        return self._run_shortcut(self.toggle_play)

    def scan_local_files(self):
        self.local_files, self.local_durations = self.music_library.scan(SESSIONS)

    def _poll_media_libraries(self):
        music_fingerprint = self.music_library.fingerprint()
        if music_fingerprint != self._music_fingerprint:
            self._music_fingerprint = music_fingerprint
            self._start_music_scan()

        video_fingerprint = self.video_library.fingerprint()
        if video_fingerprint != self._video_fingerprint:
            self._video_fingerprint = video_fingerprint
            self._refresh_external_videos()

    def _start_music_scan(self):
        self._music_scan_generation += 1
        generation = self._music_scan_generation
        if self._music_scan_running:
            return
        self._music_scan_running = True
        self._schedule_music_scan_result_check()
        threading.Thread(
            target=self._scan_music_in_background,
            args=(generation,),
            daemon=True,
        ).start()

    def _schedule_music_scan_result_check(self):
        if self._closed or self._music_scan_callback is not None:
            return
        self._music_scan_callback = self.root.after(
            10,
            self._check_music_scan_result,
        )

    def _check_music_scan_result(self):
        self._music_scan_callback = None
        if self._closed:
            return
        try:
            result = self._music_scan_results.get_nowait()
        except queue.Empty:
            if self._music_scan_running:
                self._schedule_music_scan_result_check()
            return

        kind, generation, payload = result
        if kind == "success":
            files, durations, fingerprint = payload
            self._apply_music_scan(
                generation,
                files,
                durations,
                fingerprint,
            )
        else:
            self._finish_music_scan(payload)

    def _scan_music_in_background(self, generation):
        try:
            scan_with_fingerprint = getattr(
                self.music_library,
                "scan_with_fingerprint",
                None,
            )
            if scan_with_fingerprint is None:
                files, durations = self.music_library.scan(SESSIONS)
                fingerprint = self.music_library.fingerprint()
            else:
                files, durations, fingerprint = scan_with_fingerprint(SESSIONS)
            self._music_scan_results.put(
                (
                    "success",
                    generation,
                    (files, durations, fingerprint),
                )
            )
        except Exception as error:
            self._music_scan_results.put(("error", generation, error))

    def _finish_music_scan(self, error=None, restart=False):
        self._music_scan_running = False
        if restart:
            if not self._closed:
                self._start_music_scan()
            return
        if error is not None and not self._closed:
            self.set_status(f"Không thể quét thư viện nhạc: {error}", "#EF4444")
        if not self._closed:
            self._media_watcher.start()

    def _apply_music_scan(self, generation, files, durations, fingerprint=None):
        if self._closed or generation != self._music_scan_generation:
            self._finish_music_scan(restart=not self._closed)
            return

        selected_path = self.get_current_filepath()
        old_index = self.current_track_idx
        data_changed = (
            files != self.local_files
            or durations != self.local_durations
        )
        self.local_files = files
        self.local_durations = durations
        if fingerprint is not None:
            self._music_fingerprint = fingerprint
        current_files = files.get(self.current_session, [])
        if selected_path in current_files:
            self.current_track_idx = current_files.index(selected_path)
        elif current_files:
            self.current_track_idx = min(old_index, len(current_files) - 1)
        else:
            self.current_track_idx = 0

        if selected_path and selected_path not in current_files:
            if self.playback_controller.is_active:
                self.stop_music()
        if data_changed:
            self.update_session_ui()
        self.set_status("Sẵn sàng", "#22C55E")
        self._finish_music_scan()

    def _refresh_external_videos(self):
        selected_path = self.current_video_path
        old_index = self.current_video_index or 0
        playlist = self.video_library.list_videos()
        removed_paths = set(self.video_playlist) - set(playlist)
        self.video_replay_paths.difference_update(removed_paths)
        self.video_playlist = playlist
        if selected_path in playlist:
            self.current_video_path = selected_path
        elif self._is_video_active():
            pass
        elif playlist:
            self.current_video_path = playlist[min(old_index, len(playlist) - 1)]
        else:
            self.current_video_path = None
        self.refresh_video_playlist_ui()

    def _sync_media_fingerprints(self):
        music_library = getattr(self, "music_library", None)
        music_fingerprint = getattr(music_library, "fingerprint", None)
        if music_fingerprint is not None:
            self._music_fingerprint = music_fingerprint()
        video_library = getattr(self, "video_library", None)
        video_fingerprint = getattr(video_library, "fingerprint", None)
        if video_fingerprint is not None:
            self._video_fingerprint = video_fingerprint()

    def _is_video_active(self):
        return getattr(self, "video_state", "idle") in self.VIDEO_ACTIVE_STATES

    @property
    def volume(self):
        """Compatibility view for helpers that still read the active volume."""
        return self._get_section_volume(self._active_volume_section())

    @volume.setter
    def volume(self, value):
        section = getattr(self, "_volume_section", "music")
        if section == "video":
            self.video_volume = value
        else:
            self.music_volume = value

    def _active_volume_section(self):
        return getattr(self, "_volume_section", "music")

    def _get_section_volume(self, section):
        if section == "video":
            return getattr(self, "video_volume", 50)
        return getattr(
            self,
            "music_volume",
            SESSIONS[getattr(self, "current_session", "khai_mac")]["default_volume"],
        )

    def _set_section_volume(self, section, volume):
        if section == "video":
            self.video_volume = volume
            try:
                self.projector_renderer.set_volume(volume / 100.0)
            except Exception:
                pass
            return
        self.music_volume = volume
        if self.audio_service.available:
            try:
                self.audio_service.set_volume(volume / 100.0)
            except Exception:
                pass

    def _select_volume_section(self, section):
        if section not in ("music", "video"):
            raise ValueError(f"Unknown volume section: {section}")
        self._volume_section = section
        self._refresh_volume_ui()

    def _refresh_volume_ui(self):
        section = self._active_volume_section()
        volume = self._get_section_volume(section)
        title = "NHẠC" if section == "music" else "VIDEO"
        try:
            self.volume_title_label.config(text=f"🔊  ÂM LƯỢNG {title}")
            self.volume_label.config(text=f"{volume}%")
            if volume == 0:
                self.volume_label.config(fg="#EF4444")
            elif volume <= 30:
                self.volume_label.config(fg="#F59E0B")
            else:
                self.volume_label.config(fg="#22C55E")
            self.volume_slider.set(volume)
        except Exception:
            pass

    def _set_music_button(self, text, color):
        self.play_btn.config(text=text, bg=color)

    def _set_video_button(self, text, color, state=tk.NORMAL):
        self.video_toggle_btn.config(text=text, bg=color, state=state)

    def toggle_playlist_replay(self):
        self._select_volume_section("music")
        self.playlist_replay_enabled = not self.playlist_replay_enabled
        state = "Bật" if self.playlist_replay_enabled else "Tắt"
        color = "#8B5CF6" if self.playlist_replay_enabled else "#475569"
        self.playlist_replay_btn.config(
            text=f"🔁 Lặp Playlist: {state}",
            bg=color,
        )

    def _is_current_video_replay_enabled(self):
        return bool(
            self.current_video_path
            and self.current_video_path in self.video_replay_paths
        )

    def _refresh_video_replay_button(self):
        enabled = self._is_current_video_replay_enabled()
        state = "Bật" if enabled else "Tắt"
        color = "#8B5CF6" if enabled else "#334155"
        self.video_replay_btn.config(
            text=f"🔁 Lặp Video: {state}",
            bg=color,
        )

    def toggle_video_replay(self):
        self._select_volume_section("video")
        path = self.current_video_path
        if not path:
            return
        if path in self.video_replay_paths:
            self.video_replay_paths.remove(path)
            enabled = False
        else:
            self.video_replay_paths.add(path)
            enabled = True
        self._refresh_video_replay_button()
        if not enabled and self.video_state == "restarting":
            self._invalidate_video_replay()
            self.video_state = "ended"
            self._present_video_state()
            self._resume_music_paused_for_video()
            self._select_volume_section("music")
            self.set_status("Video đã kết thúc", "#22C55E")

    def _present_video_state(self, detail=None):
        filename = os.path.basename(self.current_video_path) if self.current_video_path else ""
        presentations = {
            "idle": ("Chưa có video", "▶ Phát Video", "#22C55E", tk.NORMAL),
            "selected": (f"Đã chọn: {filename}", "▶ Phát Video", "#22C55E", tk.NORMAL),
            "starting": (f"Đang mở: {filename}", "⏳ Đang mở video...", "#64748B", tk.DISABLED),
            "restarting": (f"Đang phát lại video...\n{filename}", "⏳ Đang phát lại...", "#8B5CF6", tk.DISABLED),
            "playing": (f"Đang phát video\n{filename}", "⏸ Tạm dừng Video", "#F59E0B", tk.NORMAL),
            "paused": (f"Đang tạm dừng\n{filename}", "▶ Tiếp tục Video", "#22C55E", tk.NORMAL),
            "stopped": ("Video đã dừng", "▶ Phát Video", "#22C55E", tk.NORMAL),
            "ended": ("Video đã kết thúc", "▶ Phát Video", "#22C55E", tk.NORMAL),
            "error": (detail or f"Không thể mở video\n{filename}", "▶ Phát Video", "#22C55E", tk.NORMAL),
        }
        text, button_text, color, state = presentations[self.video_state]
        self.video_label.config(image="", text=text)
        self.video_label.image = None
        if self.video_state in ("playing", "paused"):
            self.video_label.grid_remove()
        else:
            self.video_label.grid()
        self._set_video_button(button_text, color, state)

    def _show_preview_video(self):
        self.video_label.grid_remove()

    def _resume_music_paused_for_video(self):
        if self._music_paused_for_video:
            self._music_paused_for_video = False
            if self.playback_controller.is_paused:
                if self._external_audio_active:
                    self._music_paused_for_external_audio = True
                else:
                    try:
                        self.playback_controller.resume()
                        self._set_music_button("⏸ TẠM DỪNG", "#F59E0B")
                    except Exception as error:
                        messagebox.showerror(
                            "Không thể tiếp tục nhạc nền",
                            str(error),
                        )
        self._resume_music_paused_for_external_audio()

    def _poll_external_audio(self):
        self._external_audio_poll_callback = None
        detector = self._external_audio_detector
        if self._closed or detector is None:
            return
        try:
            self._external_audio_active = detector()
        except AudioSessionDetectionError as error:
            self._disable_external_audio_monitor(error)
            return

        if self._external_audio_active:
            self._pause_music_for_external_audio()
        else:
            self._resume_music_paused_for_external_audio()

        if self._external_audio_detector is not None and not self._closed:
            self._external_audio_poll_callback = self.root.after(
                self.EXTERNAL_AUDIO_POLL_INTERVAL_MS,
                self._poll_external_audio,
            )

    def _refresh_external_audio_state(self) -> bool:
        detector = self._external_audio_detector
        if detector is None:
            return self._external_audio_active
        try:
            self._external_audio_active = detector()
        except AudioSessionDetectionError as error:
            self._disable_external_audio_monitor(error)
            return False
        return self._external_audio_active

    def _pause_music_for_external_audio(self):
        if (
            self._music_paused_for_external_audio
            or not self.playback_controller.is_playing
        ):
            return
        try:
            self.playback_controller.pause()
        except Exception as error:
            self._disable_external_audio_monitor(error)
            return

        self._music_paused_for_external_audio = True
        self._set_music_button("▶ TIẾP TỤC", "#22C55E")
        self.set_status(
            "Nhạc YEP tạm dừng: ứng dụng khác đang phát âm thanh",
            "#F59E0B",
        )

    def _resume_music_paused_for_external_audio(self):
        if (
            not self._music_paused_for_external_audio
            or self._external_audio_active
            or self._is_video_active()
        ):
            return
        self._music_paused_for_external_audio = False
        if not self.playback_controller.is_paused:
            return
        try:
            self.playback_controller.resume()
        except Exception as error:
            self._disable_external_audio_monitor(error)
            return

        self._set_music_button("⏸ TẠM DỪNG", "#F59E0B")
        self.set_status("Tiếp tục nhạc nền", "#22C55E")

    def _disable_external_audio_monitor(self, error):
        self._external_audio_detector = None
        self._external_audio_active = False
        self._music_paused_for_external_audio = False
        self.set_status(
            f"Không thể ưu tiên âm thanh ứng dụng khác: {error}",
            "#EF4444",
        )

    def _finish_video_terminal_state(
        self,
        state,
        detail=None,
        select_music_section=False,
    ):
        self.video_state = state
        self._present_video_state(detail)
        self._resume_music_paused_for_video()
        if select_music_section:
            self._select_volume_section("music")

    def _stop_active_music(self):
        self._music_paused_for_video = False
        self._music_paused_for_external_audio = False
        if not self.playback_controller.is_active:
            return
        try:
            self.playback_controller.stop()
        except Exception:
            pass
        try:
            self._set_music_button("▶ PHÁT", "#22C55E")
        except Exception:
            pass

    def switch_session(self, key):
        self._stop_active_music()
        self.current_session = key
        self.current_track_idx = 0
        self.music_volume = SESSIONS[key]["default_volume"]
        self._previous_music_volume = self.music_volume or 50
        try:
            if self.audio_service.available:
                self.audio_service.set_volume(self.music_volume / 100.0)
        except Exception:
            pass
        self._select_volume_section("music")
        self.update_session_ui()
        self.now_playing.config(text=f"Đã chọn: {SESSIONS[key]['name']}\nBấm ▶ PHÁT để phát")
        self.set_status(f"Đã chuyển: {SESSIONS[key]['name']} - Bấm PHÁT để phát", "#3B82F6")

    def update_session_ui(self):
        info = SESSIONS[self.current_session]
        files = self.local_files[self.current_session]
        durations = self.local_durations[self.current_session]
        self.visible_track_indices = list(range(len(files)))
        if self.current_track_idx not in self.visible_track_indices:
            self.current_track_idx = (
                self.visible_track_indices[0] if self.visible_track_indices else 0
            )
        total_duration = session_duration_seconds(durations)
        self.session_title.config(
            text=f"{info['name']}  •  {total_duration / 60:.1f} / 15-30 phút"
        )
        for k, btn in self.session_buttons.items():
            if k == self.current_session:
                btn.config(bg=SESSIONS[k]["color"], fg="white")
            else:
                btn.config(bg="#1E293B", fg="#CBD5E1")
        rows = []
        for track_index in self.visible_track_indices:
            duration = durations[track_index]
            title = self.get_track_title(self.current_session, track_index)
            duration_text = f"{duration / 60:.1f} phút" if duration is not None else ""
            rows.append(f"{track_index + 1}. {title}  ({duration_text})")
        rows = tuple(rows)
        if rows != getattr(self, "_track_presentation_rows", ()):
            self._updating_track_list = True
            try:
                self.track_listbox.delete(0, tk.END)
                for row in rows:
                    self.track_listbox.insert(tk.END, row)
                self._track_presentation_rows = rows
            finally:
                self._updating_track_list = False
        if self.visible_track_indices:
            self._select_track_in_listbox(self.current_track_idx)

    def get_track_title(self, session_key, track_index):
        files = self.local_files.get(session_key, [])
        path = files[track_index] if track_index < len(files) else None
        if not path:
            return "Chưa có nhạc"
        filename = os.path.splitext(os.path.basename(path))[0]
        prefix, separator, title = filename.partition("_")
        if separator and prefix.isdigit():
            for marker in ("manual_", "auto_", "relaxed_"):
                if title.startswith(marker):
                    return title[len(marker):]
            return title
        return filename

    @classmethod
    def _format_now_playing_title(cls, title):
        if len(title) <= cls.NOW_PLAYING_TITLE_LIMIT:
            return title
        return title[: cls.NOW_PLAYING_TITLE_LIMIT - 3].rstrip() + "..."

    def _select_track_in_listbox(self, track_index):
        display_index = self.visible_track_indices.index(track_index)
        if self.track_listbox.curselection() == (display_index,):
            return
        self._updating_track_list = True
        try:
            self.track_listbox.select_clear(0, tk.END)
            self.track_listbox.select_set(display_index)
            self.track_listbox.activate(display_index)
        finally:
            self._updating_track_list = False

    def _move_track_selection(self, offset):
        if not self.visible_track_indices:
            return None
        try:
            current_position = self.visible_track_indices.index(self.current_track_idx)
        except ValueError:
            current_position = 0
        next_position = (current_position + offset) % len(self.visible_track_indices)
        self.current_track_idx = self.visible_track_indices[next_position]
        self._select_track_in_listbox(self.current_track_idx)
        return self.current_track_idx

    def on_track_select(self, event):
        if getattr(self, "_updating_track_list", False):
            return
        self._select_volume_section("music")
        sel = self.track_listbox.curselection()
        if sel and sel[0] < len(self.visible_track_indices):
            selected_index = self.visible_track_indices[sel[0]]
            if selected_index == self.current_track_idx:
                return
            self._stop_active_music()
            self.current_track_idx = selected_index
            try:
                title = self.get_track_title(self.current_session, self.current_track_idx)
                self.now_playing.config(text=f"Đã chọn: {title}\nBấm ▶ PHÁT để phát")
            except Exception:
                pass

    def change_volume(self, delta):
        section = self._active_volume_section()
        new_vol = max(
            0,
            min(100, self._get_section_volume(section) + delta),
        )
        self.set_volume(round(new_vol / 5) * 5)

    def set_volume(self, vol):
        vol = round(max(0, min(100, int(vol))) / 5) * 5
        section = self._active_volume_section()
        self._volume_section = section
        self._set_section_volume(section, vol)
        self._refresh_volume_ui()

    def mute_toggle(self):
        section = self._active_volume_section()
        volume = self._get_section_volume(section)
        previous_name = f"_previous_{section}_volume"
        if volume > 0:
            setattr(self, previous_name, volume)
            self.set_volume(0)
        else:
            self.set_volume(getattr(self, previous_name, 50) or 50)

    def get_current_filepath(self):
        files = self.local_files.get(self.current_session, [])
        if self.current_track_idx < len(files):
            return files[self.current_track_idx]
        return None

    def _on_playback_stopped_early(self, mode, elapsed, stop_error):
        self._set_music_button("▶ PHÁT", "#22C55E")
        self.now_playing.config(text="Nhạc bị dừng sớm. Không tự chuyển bài.")
        details = f"Backend âm thanh báo trạng thái '{mode}' sau {elapsed:.1f} giây."
        self.set_status("Nhạc bị dừng sớm - không tự chuyển bài", "#EF4444")
        if stop_error:
            details += f"\nKhông thể đóng thiết bị âm thanh: {stop_error}"
        messagebox.showerror("Lỗi phát nhạc", details)

    def _on_playback_error(self, error):
        self.set_status(f"Không thể kiểm tra trạng thái nhạc: {error}", "#EF4444")

    def _on_track_finished(self):
        self._set_music_button("▶ PHÁT", "#22C55E")
        if self._move_track_selection(1) is None:
            self.now_playing.config(text="Không còn bài đã tải trong session này.")
            self.set_status("Danh sách không có bài đã tải", "#F59E0B")
            return
        next_title = self._format_now_playing_title(
            self.get_track_title(self.current_session, self.current_track_idx)
        )
        if self.playlist_replay_enabled:
            self.now_playing.config(text=f"Đang chuyển sang: {next_title}")
            self.set_status(
                "Đang phát bài tiếp theo trong playlist",
                "#8B5CF6",
            )
            if not self.get_current_filepath():
                self.scan_local_files()
                self.update_session_ui()
            if self.get_current_filepath():
                self.play_current()
            else:
                self.now_playing.config(text="Bài tiếp theo không còn tồn tại.")
                self.set_status("Không tìm thấy bài tiếp theo", "#EF4444")
            return
        self.now_playing.config(
            text=f"Đã hết bài. Tiếp theo: {next_title}\nBấm ▶ PHÁT để phát"
        )
        self.set_status("Đã hết bài - Bấm PHÁT để phát bài tiếp", "#F59E0B")

    def play_current(self):
        self._select_volume_section("music")
        if self._refresh_external_audio_state():
            self._pause_music_for_external_audio()
            self.set_status(
                "Nhạc YEP tạm dừng: ứng dụng khác đang phát âm thanh",
                "#F59E0B",
            )
            return
        if self._is_video_active():
            self.stop_video()
        if not self.audio_service.available:
            messagebox.showwarning(
                "Thiếu audio",
                "Không khởi tạo được thiết bị âm thanh libVLC. Hãy cài lại ứng dụng để khôi phục runtime VLC.",
            )
            return
        filepath = self.get_current_filepath()
        info = SESSIONS[self.current_session]
        track_title = self._format_now_playing_title(
            self.get_track_title(self.current_session, self.current_track_idx)
        )
        if not filepath:
            self.set_status("Chưa có nhạc - bấm Tải nhạc Session này", "#EF4444")
            if messagebox.askyesno(
                "Chưa có nhạc",
                f"Session '{info['short']}' chưa có nhạc.\nTải ngay?",
            ):
                self.download_current_session()
            return
        try:
            duration = self.local_durations[self.current_session][self.current_track_idx]
            self.playback_controller.start(
                filepath,
                self.music_volume / 100.0,
                duration,
            )
            self._set_music_button("⏸ TẠM DỪNG", "#F59E0B")
            self.now_playing.config(text=f"▶ Đang phát: {track_title}\n{info['name']}")
            self.set_status(
                f"Đang phát • {info['short']} • Vol {self.music_volume}%",
                "#22C55E",
            )
        except Exception as error:
            messagebox.showerror("Lỗi phát nhạc", str(error))

    def toggle_play(self):
        self._select_volume_section("music")
        if self._is_video_active():
            messagebox.showwarning(
                "Video đang phát",
                "Hãy dừng video trước khi phát nhạc nền.",
            )
            return
        if self.playback_controller.is_active and self._refresh_external_audio_state():
            self._pause_music_for_external_audio()
            return
        if self.playback_controller.is_paused:
            self._music_paused_for_external_audio = False
            try:
                self.playback_controller.resume()
            except Exception as error:
                messagebox.showerror("Lỗi tiếp tục phát", str(error))
                return
            self._set_music_button("⏸ TẠM DỪNG", "#F59E0B")
        elif self.playback_controller.is_playing:
            self.pause_music()
        else:
            self.play_current()

    def pause_music(self):
        self._select_volume_section("music")
        self._music_paused_for_external_audio = False
        if self.audio_service.available and self.playback_controller.is_playing:
            try:
                self.playback_controller.pause()
            except Exception as error:
                messagebox.showerror("Lỗi tạm dừng", str(error))
                return
            self._set_music_button("▶ TIẾP TỤC", "#22C55E")
            self.set_status("Tạm dừng nhạc", "#F59E0B")

    def stop_music(self):
        self._select_volume_section("music")
        self._music_paused_for_video = False
        self._music_paused_for_external_audio = False
        if self.audio_service.available:
            try:
                self.playback_controller.stop()
            except Exception:
                pass
        self._set_music_button("▶ PHÁT", "#22C55E")
        self.now_playing.config(text="Đã dừng nhạc")
        self.set_status("Đã dừng nhạc", "#94A3B8")

    def _step_track(self, offset):
        self._select_volume_section("music")
        self._stop_active_music()
        if self._move_track_selection(offset) is not None:
            self._update_track_selection_label()

    def next_track(self):
        self._step_track(1)

    def prev_track(self):
        self._step_track(-1)

    def _update_track_selection_label(self):
        title = self._format_now_playing_title(
            self.get_track_title(self.current_session, self.current_track_idx)
        )
        self.now_playing.config(
            text=f"Đã chọn: {title}\nBấm ▶ PHÁT để phát"
        )

    def download_current_session(self):
        self.download_controller.download_session(self.current_session)

    def replace_selected_track(self):
        if self.current_track_idx not in self.visible_track_indices:
            messagebox.showwarning(
                "Chưa chọn bài",
                "Hãy chọn một bài trong playlist trước khi thay file nhạc.",
            )
            return

        source_path = filedialog.askopenfilename(
            title="Chọn file nhạc thay thế",
            filetypes=[
                ("File nhạc MP3/WAV", "*.mp3 *.wav"),
                ("Tất cả file", "*.*"),
            ],
        )
        if not source_path:
            return

        selected_path = self.get_current_filepath()
        configured_track_index = get_file_track_index(
            selected_path,
            SESSIONS[self.current_session]["tracks"],
        ) if selected_path else None
        if configured_track_index is None:
            messagebox.showerror(
                "Không thể thay file nhạc",
                "Không xác định được chủ đề gốc của bài đang chọn.",
            )
            return

        try:
            self.music_library.replace_track_file(
                self.current_session,
                configured_track_index,
                source_path,
                SESSIONS[self.current_session]["tracks"],
            )
        except (OSError, ValueError) as error:
            messagebox.showerror("Không thể thay file nhạc", str(error))
            return

        if self.playback_controller.is_active:
            self.stop_music()
        self.scan_local_files()
        self.update_session_ui()
        self._sync_media_fingerprints()
        title = self.get_track_title(self.current_session, self.current_track_idx)
        self.download_label.config(text=f"Đã thay bằng file: {title}")
        self.set_status("Đã thay file nhạc cho bài đang chọn", "#22C55E")

    def download_all(self):
        self.download_controller.download_all()

    def show_missing_downloader(self):
        messagebox.showwarning("Thiếu yt-dlp", "Chạy: pip install yt-dlp")

    def show_missing_ffmpeg(self):
        self.download_label.config(text="Chưa tìm thấy ffmpeg để chuyển đổi MP3.")
        messagebox.showwarning(
            "Chưa có ffmpeg",
            "Không tìm thấy ffmpeg để chuyển đổi MP3.\n"
            "Hãy cài lại ứng dụng hoặc cài ffmpeg rồi thử lại.",
        )

    def on_download_started(self):
        self.download_progress.start(10)

    def on_session_started(self, session):
        self.set_status(f"Đang tải: {session['short']}...", "#8B5CF6")

    def on_download_progress(self, message):
        self.download_label.config(text=message)

    def on_library_updated(self):
        self.scan_local_files()
        self.update_session_ui()
        self._sync_media_fingerprints()

    def on_session_downloaded(
        self,
        key: str,
        result: DownloadResult,
        show_popup: bool,
    ) -> None:
        configured_total = len(SESSIONS[key]["tracks"])
        playlist_total = len(self.local_files[key])
        minutes = session_duration_seconds(self.local_durations[key]) / 60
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
                    f"tổng {minutes:.1f} phút: {SESSIONS[key]['name']}",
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
        self.download_label.config(text=f"Không tải được bài nào. Lỗi: {error_text[:100]}")
        self.set_status("Không tải được - xem lỗi bên dưới", "#EF4444")
        if show_popup:
            messagebox.showerror(
                "Không tải được nhạc",
                f"Không tải được bài nào trong session {SESSIONS[key]['name']}.\n\n"
                f"Lỗi: {error_text}\n\n"
                "Cách sửa nhanh:\n"
                "1. Chạy: pip install -U yt-dlp\n"
                "2. Chạy lại fix.bat để cài ffmpeg mới nhất\n"
                "3. Kiểm tra mạng / thử lại sau 1-2 phút",
            )

    def on_all_sessions_downloaded(self):
        incomplete = []
        for key, session in SESSIONS.items():
            duration = session_duration_seconds(self.local_durations[key])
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

    def on_download_failed(self, error: Exception):
        self.set_status("Không tải được - xem lỗi bên dưới", "#EF4444")
        self.download_label.config(text=f"Lỗi tải nhạc: {str(error)[:100]}")
        messagebox.showerror("Lỗi tải nhạc", str(error))

    def on_download_finished(self):
        self.download_progress.stop()

    def import_video(self):
        paths = filedialog.askopenfilenames(
            title="Import video nền",
            filetypes=[
                (
                    "Video",
                    "*.mp4 *.mov *.mkv *.avi *.m4v *.webm *.wmv *.mpeg *.mpg",
                ),
                ("All", "*.*"),
            ],
        )
        if not paths:
            return

        result = self.video_library.import_files(list(paths))
        imported = []
        for destination in result.imported_paths:
            if destination not in self.video_playlist:
                self.video_playlist.append(destination)
                imported.append(destination)

        if imported:
            is_video_active = self._is_video_active()
            if self.current_video_index is None or not is_video_active:
                self.current_video_index = self.video_playlist.index(imported[0])
                self.current_video_path = imported[0]
            self.refresh_video_playlist_ui()
            self.set_status(
                f"Đã import {len(imported)} video vào danh sách",
                "#22C55E",
            )
            self._video_fingerprint = self.video_library.fingerprint()
        elif not result.failures:
            self.set_status("Các video đã có trong danh sách", "#22C55E")

        if result.failures:
            messagebox.showerror(
                "Import video chưa hoàn tất",
                "Không thể import một số video:\n\n"
                + "\n".join(
                    f"{failure.filename}: {failure.error}"
                    for failure in result.failures
                ),
            )

    def refresh_video_playlist_ui(self):
        if not hasattr(self, "video_listbox"):
            return
        self._updating_video_list = True
        try:
            self.video_listbox.delete(0, tk.END)
            for index, path in enumerate(self.video_playlist):
                self.video_listbox.insert(
                    tk.END,
                    f"{index + 1}. {os.path.basename(path)}",
                )
            self._reconcile_video_selection()
            if self.current_video_index is not None:
                self.video_listbox.select_set(self.current_video_index)
                self.video_listbox.activate(self.current_video_index)
        finally:
            self._updating_video_list = False
        self._refresh_video_replay_button()

    def _reconcile_video_selection(self):
        if self.current_video_path in self.video_playlist:
            self.current_video_index = self.video_playlist.index(
                self.current_video_path
            )
        elif self.video_playlist:
            self.current_video_index = 0
            self.current_video_path = self.video_playlist[0]
        else:
            self.current_video_index = None
            self.current_video_path = None
        if not self._is_video_active():
            self.video_state = "selected" if self.current_video_path else "idle"
            self._present_video_state()

    def _confirm_video_change(self, path):
        if not self.current_video_path or path == self.current_video_path:
            return True
        if not (
            self._is_current_video_replay_enabled()
            or self._is_video_active()
        ):
            return True
        current_name = os.path.basename(self.current_video_path)
        next_name = os.path.basename(path)
        return messagebox.askokcancel(
            "Chuyển video?",
            f"Chuyển sang '{next_name}' sẽ dừng hoặc rời video "
            f"'{current_name}'.\n\nBạn có muốn tiếp tục không?",
        )

    def _apply_video_selection(self, index):
        self._select_volume_section("video")
        path = self.video_playlist[index]
        if path == self.current_video_path:
            self._refresh_video_replay_button()
            return True
        if not self._confirm_video_change(path):
            self.refresh_video_playlist_ui()
            return False
        if self._is_video_active():
            self.stop_video()
        else:
            self._invalidate_video_replay()
        self.current_video_index = index
        self.current_video_path = path
        self.video_state = "selected"
        self.refresh_video_playlist_ui()
        # stop_video() may be used while replacing an active video. The
        # destination context is still video, so discard any stale section.
        self._select_volume_section("video")
        return True

    def on_video_select(self, event):
        if getattr(self, "_updating_video_list", False):
            return
        self._select_volume_section("video")
        selection = self.video_listbox.curselection()
        if selection and selection[0] < len(self.video_playlist):
            self._apply_video_selection(selection[0])

    def _step_video(self, step: int):
        self._select_volume_section("video")
        if not self.video_playlist:
            messagebox.showwarning(
                "Chưa có video",
                "Import video trước khi chọn video kế tiếp.",
            )
            return
        current_index = self.current_video_index or 0
        next_index = current_index + step
        if not 0 <= next_index < len(self.video_playlist):
            self.set_status(
                "Không còn video nào theo hướng đã chọn",
                "#F59E0B",
            )
            return
        self._apply_video_selection(next_index)

    def previous_video(self):
        self._step_video(-1)

    def next_video(self):
        self._step_video(1)

    def toggle_video_playback(self):
        self._select_volume_section("video")
        if self.video_state == "starting":
            return
        if self.video_state == "playing":
            try:
                self.projector_renderer.pause()
            except Exception as error:
                messagebox.showerror("Không thể tạm dừng video", str(error))
                return
            self.video_state = "paused"
            self._present_video_state()
            self.set_status("Video đang tạm dừng", "#F59E0B")
            return
        if self.video_state == "paused":
            try:
                self.projector_renderer.resume()
            except Exception as error:
                messagebox.showerror("Không thể tiếp tục video", str(error))
                return
            self.video_state = "playing"
            self._present_video_state()
            self.set_status("Đang chiếu video nền", "#3B82F6")
            return
        if not self.current_video_path:
            messagebox.showwarning(
                "Chưa có video",
                "Hãy import video trước khi phát.",
            )
            return
        self.play_video(self.current_video_path)

    def play_video(self, path, replay=False):
        self._select_volume_section("video")
        if not path or not os.path.isfile(path):
            self.video_replay_paths.discard(path)
            if replay:
                self._finish_video_terminal_state(
                    "ended",
                    select_music_section=True,
                )
            messagebox.showwarning(
                "Không thấy video",
                f"Không tìm thấy file:\n{path}",
            )
            return

        self._cancel_video_replay_callback()
        if not replay:
            self._video_generation += 1
        generation = self._video_generation
        self.projector_renderer.stop()
        self.current_video_path = path
        if path in self.video_playlist:
            self.current_video_index = self.video_playlist.index(path)
            self.refresh_video_playlist_ui()
        self.video_state = "restarting" if replay else "starting"
        self._present_video_state()
        try:
            if self.playback_controller.is_playing:
                self.playback_controller.pause()
                self._music_paused_for_video = True
                self._set_music_button("▶ TIẾP TỤC", "#22C55E")
            bounds = get_secondary_display_geometry()
            if not self.projector_renderer.available:
                raise RuntimeError(
                    "Runtime libVLC không khả dụng. Hãy cài lại ứng dụng để khôi phục libvlc.dll và thư mục plugins."
                )
            self.projector_renderer.set_volume(
                self._get_section_volume("video") / 100.0
            )
            preview_hwnd = None
            if bounds is None:
                self.video_preview_host.update_idletasks()
                preview_hwnd = self.video_preview_host.winfo_id()
            self.projector_renderer.start(
                path,
                bounds,
                preview_hwnd=preview_hwnd,
                repeat=self._is_current_video_replay_enabled(),
                on_finished=lambda: self._on_video_finished(generation, path),
                on_error=lambda error: self._on_native_video_error(
                    error,
                    generation,
                ),
            )
        except Exception as failure:
            self._invalidate_video_replay()
            self.projector_renderer.stop()
            self._finish_video_terminal_state(
                "error",
                str(failure),
                select_music_section=True,
            )
            self.set_status("Không thể phát video", "#EF4444")
            messagebox.showerror(
                "Không thể phát video",
                str(failure),
            )
            return

        self.current_video_path = path
        self.video_state = "playing"
        self._set_video_button("⏸ Tạm dừng Video", "#F59E0B")
        self._show_preview_video()
        if bounds is None:
            self.set_status("Không tìm thấy màn hình thứ hai; phát video trong ứng dụng", "#3B82F6")
        else:
            self.set_status("Đang chiếu video nền trên màn hình thứ hai", "#3B82F6")

    def _on_native_video_error(self, error, generation=None):
        if generation is not None and generation != self._video_generation:
            return
        self._invalidate_video_replay()
        self.projector_renderer.stop()
        self._finish_video_terminal_state(
            "error",
            str(error),
            select_music_section=True,
        )
        self.set_status("Video gặp lỗi", "#EF4444")
        messagebox.showwarning("Không mở được projector native", str(error))

    def _on_video_finished(self, generation=None, path=None):
        generation = self._video_generation if generation is None else generation
        path = self.current_video_path if path is None else path
        if generation != self._video_generation:
            return
        if (
            self._should_replay_video(generation, path)
            and getattr(
                self.projector_renderer,
                "is_native_repeat_active",
                False,
            )
        ):
            # libVLC owns this loop inside the existing media/player. Do not
            # release the players, HWND, decoder or audio output at the native
            # repeat boundary, otherwise a visible/audible restart gap returns.
            self.video_state = "playing"
            return
        self.projector_renderer.stop()
        if self._should_replay_video(generation, path):
            self.video_state = "restarting"
            self._present_video_state()
            self.set_status("Đang phát lại video...", "#8B5CF6")
            self._video_replay_callback = self.root.after(
                0,
                lambda: self._restart_video(generation, path),
            )
            return
        self._finish_video_terminal_state("ended")
        self.set_status("Video kết thúc • bấm Kế tiếp để phát video sau", "#22C55E")

    def _should_replay_video(self, generation, path):
        return bool(
            generation == self._video_generation
            and path
            and path in self.video_replay_paths
            and path == self.current_video_path
            and path in self.video_playlist
            and os.path.isfile(path)
            and not self._closed
        )

    def stop_video(self, resume_music=True):
        self._invalidate_video_replay()
        was_active = self._is_video_active()
        self.projector_renderer.stop()
        try:
            self.video_state = (
                "stopped"
                if was_active
                else ("selected" if self.current_video_path else "idle")
            )
            self._present_video_state()
        except tk.TclError:
            pass
        if resume_music:
            self._resume_music_paused_for_video()
        if was_active:
            self.set_status("Đã dừng video", "#94A3B8")

    def _restart_video(self, generation, path):
        self._video_replay_callback = None
        if not self._should_replay_video(generation, path):
            if (
                generation == self._video_generation
                and path
                and not os.path.isfile(path)
            ):
                self.video_replay_paths.discard(path)
                self._finish_video_terminal_state(
                    "ended",
                    select_music_section=True,
                )
            return
        self.play_video(path, replay=True)

    def _cancel_video_replay_callback(self):
        callback = getattr(self, "_video_replay_callback", None)
        self._video_replay_callback = None
        if callback is not None:
            try:
                self.root.after_cancel(callback)
            except tk.TclError:
                pass

    def _invalidate_video_replay(self):
        self._video_generation = getattr(self, "_video_generation", 0) + 1
        self._cancel_video_replay_callback()

    def set_status(self, text, color="#22C55E"):
        try:
            self.status_label.config(text="● " + text, fg=color)
        except Exception:
            pass

    def close(self):
        """Stop active work and release media players before destroying Tk."""
        self._closed = True
        self._invalidate_video_replay()
        self._music_scan_generation += 1
        watcher = getattr(self, "_media_watcher", None)
        if watcher is not None:
            watcher.close()
        callback = getattr(self, "_music_scan_callback", None)
        self._music_scan_callback = None
        if callback is not None:
            try:
                self.root.after_cancel(callback)
            except tk.TclError:
                pass
        callback = getattr(self, "_external_audio_poll_callback", None)
        self._external_audio_poll_callback = None
        if callback is not None:
            try:
                self.root.after_cancel(callback)
            except tk.TclError:
                pass
        try:
            self.projector_renderer.close()
        except Exception:
            pass
        try:
            self.audio_service.close()
        except Exception:
            pass
        try:
            self.root.destroy()
        except tk.TclError:
            pass

