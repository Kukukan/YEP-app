"""Tkinter window and view adapters for YEP Music Controller."""

import os
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
from typing import Optional

import imageio_ffmpeg

from controllers.download_controller import DownloadController
from controllers.playback_controller import PlaybackController
from config import MUSIC_DIR
from domain import SESSIONS, session_duration_seconds
from services.audio_service import AudioPlayer
from services.display_service import (
    get_secondary_display_geometry,
)
from services.music_download_service import DownloadResult, MusicDownloader
from services.music_library import MusicLibraryPort, get_file_track_index
from services.video_renderer import ProjectorRenderer
from services.video_library import VideoLibraryPort


class MainWindow:
    def __init__(
        self,
        root,
        audio_service: AudioPlayer,
        music_library: MusicLibraryPort,
        downloader: MusicDownloader,
        projector_renderer: ProjectorRenderer,
        video_library: VideoLibraryPort,
    ):
        self.root = root
        self.audio_service = audio_service
        self.music_library = music_library
        self.downloader = downloader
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
        self._music_paused_for_video = False
        self.volume = SESSIONS[self.current_session]["default_volume"]
        self.playback_controller = PlaybackController(
            self.audio_service,
            self.root.after,
            self._on_track_finished,
            self._on_playback_stopped_early,
            self._on_playback_error,
        )
        self.download_controller = DownloadController(
            self.downloader,
            SESSIONS,
            MUSIC_DIR,
            imageio_ffmpeg.get_ffmpeg_exe,
            self.root.after,
            self,
        )
        self.local_files = {}
        self.local_durations = {}
        self.visible_track_indices = []
        self.scan_local_files()
        self.build_ui()
        self.bind_keys()
        self.update_session_ui()
        self.update_volume_ui()
        self.root.protocol("WM_DELETE_WINDOW", self.close)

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
        # Chi nut PHAT moi phat - double-click chi doi bai, KHONG tu phat
        video_box = tk.Frame(left, bg="#0F172A")
        video_box.grid(row=2, column=0, sticky="nsew", padx=12, pady=(0, 12))
        video_box.grid_columnconfigure(0, weight=1)
        video_box.grid_rowconfigure(1, weight=9, minsize=180)
        video_box.grid_rowconfigure(2, weight=2, minsize=55)
        tk.Label(video_box, text="🎬  VIDEO NỀN", font=("Segoe UI", 10, "bold"), bg="#0F172A", fg="white", anchor="w").grid(row=0, column=0, sticky="ew", padx=8, pady=6)
        self.video_label = tk.Label(video_box, text="Chưa có video", font=("Segoe UI", 10), bg="black", fg="#64748B")
        self.video_label.grid(row=1, column=0, sticky="nsew", padx=8, pady=(0, 8))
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
        tk.Label(
            video_box,
            text="Tiếng video phát qua loa mặc định Windows",
            font=("Segoe UI", 8),
            bg="#0F172A",
            fg="#94A3B8",
            anchor="w",
        ).grid(row=4, column=0, sticky="ew", padx=8, pady=(0, 5))
        self.refresh_video_playlist_ui()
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
        ).pack()
        vol_box = tk.Frame(right, bg="#0F172A", highlightthickness=1, highlightbackground="#334155")
        vol_box.grid(row=4, column=0, sticky="ew", padx=12, pady=(10, 5))
        tk.Label(vol_box, text="🔊  ÂM LƯỢNG", font=("Segoe UI", 10, "bold"), bg="#0F172A", fg="white").pack(pady=(10, 2))
        self.volume_label = tk.Label(vol_box, text="50%", font=("Segoe UI", 28, "bold"), bg="#0F172A", fg="#22C55E")
        self.volume_label.pack()
        self.volume_slider = tk.Scale(vol_box, from_=0, to=100, orient="horizontal", bg="#0F172A", fg="white", troughcolor="#334155", highlightthickness=0, resolution=5, command=lambda v: self.set_volume(int(float(v)), from_slider=True))
        self.volume_slider.pack(fill="x", padx=10, pady=4)
        vbtn2 = tk.Frame(vol_box, bg="#0F172A")
        vbtn2.pack(pady=(0, 10))
        tk.Button(vbtn2, text="− 5%", font=("Segoe UI", 10, "bold"), bg="#334155", fg="white", width=10, relief="flat", command=lambda: self.change_volume(-5)).pack(side="left", padx=4)
        tk.Button(vbtn2, text="+ 5%", font=("Segoe UI", 10, "bold"), bg="#3B82F6", fg="white", width=10, relief="flat", command=lambda: self.change_volume(5)).pack(side="left", padx=4)
        tk.Button(vol_box, text="🔇 Tắt tiếng (M)", bg="#475569", fg="white", font=("Segoe UI", 8), relief="flat", command=self.mute_toggle).pack(pady=(0, 10))
        dl_box = tk.Frame(right, bg="#1E293B")
        dl_box.grid(row=5, column=0, sticky="new", padx=12, pady=7)
        tk.Label(dl_box, text="⬇  TẢI NHẠC (15-30 phút/session)", font=("Segoe UI", 10, "bold"), bg="#1E293B", fg="white", anchor="w").pack(fill="x")
        tk.Button(dl_box, text="⬇ Tải nhạc Session này", font=("Segoe UI", 9, "bold"), bg="#8B5CF6", fg="white", relief="flat", pady=6, command=self.download_current_session).pack(fill="x", pady=3)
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
        tk.Button(dl_box, text="⬇ Tải TẤT CẢ 6 Session", font=("Segoe UI", 9, "bold"), bg="#7C3AED", fg="white", relief="flat", pady=6, command=self.download_all).pack(fill="x", pady=3)
        self.download_progress = ttk.Progressbar(dl_box, mode="indeterminate")
        self.download_progress.pack(fill="x", pady=4)
        self.download_label = tk.Label(dl_box, text="", font=("Segoe UI", 8), bg="#1E293B", fg="#94A3B8", justify="left", anchor="w")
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

    def _is_video_active(self):
        projector_renderer = getattr(self, "projector_renderer", None)
        return (
            bool(projector_renderer and projector_renderer.is_playing)
            or bool(projector_renderer and projector_renderer.is_paused)
        )

    def _set_music_button(self, text, color):
        self.play_btn.config(text=text, bg=color)

    def _set_video_button(self, text, color, state=tk.NORMAL):
        self.video_toggle_btn.config(text=text, bg=color, state=state)

    def _stop_active_music(self):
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
        self.set_volume(SESSIONS[key]["default_volume"])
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
        self.track_listbox.delete(0, tk.END)
        for track_index in self.visible_track_indices:
            duration = durations[track_index]
            title = self.get_track_title(self.current_session, track_index)
            duration_text = f"{duration / 60:.1f} phút" if duration is not None else ""
            self.track_listbox.insert(
                tk.END,
                f"{track_index + 1}. {title}  ({duration_text})",
            )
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

    def _select_track_in_listbox(self, track_index):
        display_index = self.visible_track_indices.index(track_index)
        self.track_listbox.select_clear(0, tk.END)
        self.track_listbox.select_set(display_index)
        self.track_listbox.activate(display_index)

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
        sel = self.track_listbox.curselection()
        if sel and sel[0] < len(self.visible_track_indices):
            self._stop_active_music()
            self.current_track_idx = self.visible_track_indices[sel[0]]
            try:
                title = self.get_track_title(self.current_session, self.current_track_idx)
                self.now_playing.config(text=f"Đã chọn: {title}\nBấm ▶ PHÁT để phát")
            except Exception:
                pass

    def change_volume(self, delta):
        new_vol = max(0, min(100, self.volume + delta))
        self.set_volume(round(new_vol / 5) * 5)

    def set_volume(self, vol, from_slider=False):
        vol = round(max(0, min(100, int(vol))) / 5) * 5
        self.volume = vol
        if self.audio_service.available:
            try:
                self.audio_service.set_volume(vol / 100.0)
            except Exception:
                pass
        try:
            self.projector_renderer.set_volume(vol / 100.0)
        except Exception:
            pass
        self.update_volume_ui()
        if not from_slider:
            try:
                self.volume_slider.set(vol)
            except Exception:
                pass

    def update_volume_ui(self):
        self.volume_label.config(text=f"{self.volume}%")
        if self.volume == 0:
            self.volume_label.config(fg="#EF4444")
        elif self.volume <= 30:
            self.volume_label.config(fg="#F59E0B")
        else:
            self.volume_label.config(fg="#22C55E")
        try:
            self.volume_slider.set(self.volume)
        except Exception:
            pass

    def mute_toggle(self):
        if self.volume > 0:
            self._prev_vol = self.volume
            self.set_volume(0)
        else:
            self.set_volume(getattr(self, "_prev_vol", 50) or 50)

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
        next_title = self.get_track_title(self.current_session, self.current_track_idx)
        self.now_playing.config(
            text=f"Đã hết bài. Tiếp theo: {next_title}\nBấm ▶ PHÁT để phát"
        )
        self.set_status("Đã hết bài - Bấm PHÁT để phát bài tiếp", "#F59E0B")

    def play_current(self):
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
        track_title = self.get_track_title(self.current_session, self.current_track_idx)
        if not filepath:
            self.set_status("Chưa có nhạc - bấm Tải nhạc Session này", "#EF4444")
            if messagebox.askyesno("Chưa có nhạc", f"Session '{info['short']}' chưa có nhạc.\nTải ngay?"):
                self.download_current_session()
            return
        try:
            duration = self.local_durations[self.current_session][self.current_track_idx]
            self.playback_controller.start(
                filepath,
                self.volume / 100.0,
                duration,
            )
            self._set_music_button("⏸ TẠM DỪNG", "#F59E0B")
            self.now_playing.config(text=f"▶ Đang phát: {track_title}\n{info['name']}")
            self.set_status(f"Đang phát • {info['short']} • Vol {self.volume}%", "#22C55E")
        except Exception as error:
            messagebox.showerror("Lỗi phát nhạc", str(error))

    def toggle_play(self):
        if self._is_video_active():
            messagebox.showwarning(
                "Video đang phát",
                "Hãy dừng video trước khi phát nhạc nền.",
            )
            return
        if self.playback_controller.is_paused:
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
        if self.audio_service.available and self.playback_controller.is_playing:
            try:
                self.playback_controller.pause()
            except Exception as error:
                messagebox.showerror("Lỗi tạm dừng", str(error))
                return
            self._set_music_button("▶ TIẾP TỤC", "#22C55E")
            self.set_status("Tạm dừng nhạc", "#F59E0B")

    def stop_music(self):
        if self.audio_service.available:
            try:
                self.playback_controller.stop()
            except Exception:
                pass
        self._set_music_button("▶ PHÁT", "#22C55E")
        self.now_playing.config(text="Đã dừng nhạc")
        self.set_status("Đã dừng nhạc", "#94A3B8")

    def next_track(self):
        self._stop_active_music()
        if self._move_track_selection(1) is not None:
            self._update_track_selection_label()

    def prev_track(self):
        self._stop_active_music()
        if self._move_track_selection(-1) is not None:
            self._update_track_selection_label()

    def _update_track_selection_label(self):
        title = self.get_track_title(self.current_session, self.current_track_idx)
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
            if not is_video_active:
                self.video_label.config(
                    image="",
                    text=f"Đã import {len(self.video_playlist)} video",
                )
                self.video_label.image = None
            self.set_status(
                f"Đã import {len(imported)} video vào danh sách",
                "#22C55E",
            )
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
        self.video_listbox.delete(0, tk.END)
        for index, path in enumerate(self.video_playlist):
            self.video_listbox.insert(
                tk.END,
                f"{index + 1}. {os.path.basename(path)}",
            )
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
        if self.current_video_index is not None:
            self.video_listbox.select_set(self.current_video_index)
            self.video_listbox.activate(self.current_video_index)
        self._updating_video_list = False

    def on_video_select(self, event):
        if getattr(self, "_updating_video_list", False):
            return
        selection = self.video_listbox.curselection()
        if selection and selection[0] < len(self.video_playlist):
            self.current_video_index = selection[0]
            self.current_video_path = self.video_playlist[selection[0]]

    def _step_video(self, step: int):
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
        self.current_video_index = next_index
        self.current_video_path = self.video_playlist[next_index]
        self.refresh_video_playlist_ui()
        self.play_video(self.current_video_path)

    def previous_video(self):
        self._step_video(-1)

    def next_video(self):
        self._step_video(1)

    def toggle_video_playback(self):
        if self.projector_renderer.is_playing:
            try:
                self.projector_renderer.pause()
            except Exception as error:
                messagebox.showerror("Không thể tạm dừng video", str(error))
                return
            self._set_video_button("▶ Tiếp tục Video", "#22C55E")
            self.set_status("Video đang tạm dừng", "#F59E0B")
            return
        if self.projector_renderer.is_paused:
            try:
                self.projector_renderer.resume()
            except Exception as error:
                messagebox.showerror("Không thể tiếp tục video", str(error))
                return
            self._set_video_button("⏸ Tạm dừng Video", "#F59E0B")
            self.set_status("Đang chiếu video nền", "#3B82F6")
            return
        if not self.current_video_path:
            messagebox.showwarning(
                "Chưa có video",
                "Hãy import video trước khi phát.",
            )
            return
        self.play_video(self.current_video_path)

    def play_video(self, path):
        if not path or not os.path.isfile(path):
            messagebox.showwarning(
                "Không thấy video",
                f"Không tìm thấy file:\n{path}",
            )
            return

        self.stop_video(resume_music=False)
        self.current_video_path = path
        if path in self.video_playlist:
            self.current_video_index = self.video_playlist.index(path)
            self.refresh_video_playlist_ui()
        try:
            if self.playback_controller.is_playing:
                self.playback_controller.pause()
                self._music_paused_for_video = True
                self._set_music_button("▶ TIẾP TỤC", "#22C55E")
            bounds = get_secondary_display_geometry()
            if bounds is None:
                raise RuntimeError(
                    "Không tìm thấy màn hình thứ hai. Hãy bật chế độ Extend trong Windows trước khi phát video."
                )
            if not self.projector_renderer.available:
                raise RuntimeError(
                    "Runtime libVLC không khả dụng. Hãy cài lại ứng dụng để khôi phục libvlc.dll và thư mục plugins."
                )
            self.projector_renderer.set_volume(self.volume / 100.0)
            self.projector_renderer.start(
                path,
                bounds,
                on_finished=self._on_video_finished,
                on_error=self._on_native_video_error,
            )
        except Exception as failure:
            self.stop_video()
            messagebox.showerror(
                "Không thể phát video",
                str(failure),
            )
            return

        self.current_video_path = path
        self.video_label.config(
            image="",
            text="Video đang phát trên màn hình thứ hai\nPreview trực tiếp đã tắt để giữ FPS projector.",
        )
        self.video_label.image = None
        self._set_video_button("⏸ Tạm dừng Video", "#F59E0B")
        self.set_status(
            "Đang chiếu lên màn hình thứ hai • tiếng ra loa mặc định Windows",
            "#3B82F6",
        )

    def _on_native_video_error(self, error):
        self.stop_video()
        messagebox.showwarning("Không mở được projector native", str(error))

    def _on_video_finished(self):
        self.stop_video()
        self.video_label.config(image="", text="Video đã kết thúc")
        self.video_label.image = None
        self.set_status("Video kết thúc • bấm Kế tiếp để phát video sau", "#22C55E")

    def stop_video(self, resume_music=True):
        self.projector_renderer.stop()
        try:
            self.video_label.config(image="", text="⏹ Video đã dừng")
            self.video_label.image = None
            self._set_video_button("▶ Phát Video", "#22C55E")
        except tk.TclError:
            pass
        if resume_music and self._music_paused_for_video:
            if self.playback_controller.is_paused:
                try:
                    self.playback_controller.resume()
                    self._set_music_button("⏸ DỪNG", "#F59E0B")
                except Exception as error:
                    messagebox.showerror(
                        "Không thể tiếp tục nhạc nền",
                        str(error),
                    )
            self._music_paused_for_video = False
        self.set_status("Đã dừng VIDEO", "#EF4444")

    def set_status(self, text, color="#22C55E"):
        try:
            self.status_label.config(text="● " + text, fg=color)
        except Exception:
            pass

    def close(self):
        """Stop active work and release media players before destroying Tk."""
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

