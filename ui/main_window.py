"""Tkinter window and view adapters for YEP Music Controller."""

import os
import threading
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
from typing import Optional

from controllers.download_controller import DownloadController
from controllers.playback_controller import PlaybackController
from controllers.video_controller import VideoPlaybackController
from config import MUSIC_DIR
from domain import SESSIONS, session_duration_seconds
from services.audio_service import AudioPlayer
from services.display_service import get_secondary_display_geometry
from services.music_download_service import DownloadResult, MusicDownloader
from services.music_library import MusicLibraryPort
from services.video_service import (
    VideoPlayer,
    get_ffmpeg_path,
)
from services.video_library import VideoLibraryPort


class MainWindow:
    def __init__(
        self,
        root,
        audio_service: AudioPlayer,
        music_library: MusicLibraryPort,
        downloader: MusicDownloader,
        video_service: VideoPlayer,
        video_audio_service: AudioPlayer,
        video_library: VideoLibraryPort,
    ):
        self.root = root
        self.audio_service = audio_service
        self.music_library = music_library
        self.downloader = downloader
        self.video_service = video_service
        self.video_audio_service = video_audio_service
        self.video_library = video_library
        self.video_controller = VideoPlaybackController(
            self.video_service,
            self.root.after,
            self._render_video_frame,
            self._on_video_decode_error,
            self._on_video_finished,
        )
        self.root.title("YEP 2026 - Music Controller")
        self.root.geometry("1080x760")
        self.root.configure(bg="#0F172A")
        self.root.minsize(950, 680)
        self.current_session = "khai_mac"
        self.current_track_idx = 0
        self.video_playlist = self.video_library.list_videos()
        self.current_video_index: Optional[int] = (
            0 if self.video_playlist else None
        )
        self.current_video_path: Optional[str] = (
            self.video_playlist[0] if self.video_playlist else None
        )
        self._video_start_request = 0
        self._video_starting = False
        self.video_audio_path: Optional[str] = None
        self.projector_window = None
        self.projector_label = None
        self.projector_bounds = None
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
            lambda: get_ffmpeg_path() or self.video_service.ffmpeg_path,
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

    def build_ui(self):
        header = tk.Frame(self.root, bg="#0F172A", height=60)
        header.pack(fill="x", padx=16, pady=(12, 4))
        tk.Label(header, text="🎉  YEAR END PARTY", font=("Segoe UI", 20, "bold"), bg="#0F172A", fg="white").pack(side="left")
        self.status_label = tk.Label(header, text="● Sẵn sàng", font=("Segoe UI", 10, "bold"), bg="#0F172A", fg="#22C55E")
        self.status_label.pack(side="right")
        sess_frame = tk.Frame(self.root, bg="#0F172A")
        sess_frame.pack(fill="x", padx=16, pady=6)
        self.session_buttons = {}
        keys = list(SESSIONS.keys())
        for row in range(2):
            btn_row = tk.Frame(sess_frame, bg="#0F172A")
            btn_row.pack(fill="x", pady=2)
            for col in range(3):
                key = keys[row * 3 + col]
                info = SESSIONS[key]
                btn = tk.Button(btn_row, text=info["name"], font=("Segoe UI", 11, "bold"), bg="#1E293B", fg="white", activebackground=info["color"], relief="flat", cursor="hand2", height=2, command=lambda k=key: self.switch_session(k))
                btn.pack(side="left", fill="x", expand=True, padx=4)
                self.session_buttons[key] = btn
        main = tk.Frame(self.root, bg="#0F172A")
        main.pack(fill="both", expand=True, padx=16, pady=6)
        left = tk.Frame(main, bg="#1E293B")
        left.pack(side="left", fill="both", expand=True, padx=(0, 8))
        self.session_title = tk.Label(left, text="", font=("Segoe UI", 13, "bold"), bg="#1E293B", fg="white", anchor="w")
        self.session_title.pack(fill="x", padx=12, pady=(12, 6))
        self.track_listbox = tk.Listbox(left, font=("Segoe UI", 11), bg="#0F172A", fg="white", selectbackground="#3B82F6", selectforeground="white", relief="flat", height=7, activestyle="none")
        self.track_listbox.pack(fill="x", padx=12, pady=6)
        self.track_listbox.bind("<<ListboxSelect>>", self.on_track_select)
        # Chi nut PHAT moi phat - double-click chi doi bai, KHONG tu phat
        video_box = tk.Frame(left, bg="#0F172A")
        video_box.pack(fill="both", expand=True, padx=12, pady=(4, 12))
        tk.Label(video_box, text="🎬  VIDEO NỀN", font=("Segoe UI", 10, "bold"), bg="#0F172A", fg="white", anchor="w").pack(fill="x", padx=8, pady=6)
        self.video_label = tk.Label(video_box, text="Chưa có video", font=("Segoe UI", 10), bg="black", fg="#64748B", width=52, height=6)
        self.video_label.pack(fill="both", expand=True, padx=8, pady=(0, 8))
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
        self.video_listbox.pack(fill="x", padx=8, pady=(0, 6))
        self.video_listbox.bind("<<ListboxSelect>>", self.on_video_select)
        vbtn = tk.Frame(video_box, bg="#0F172A")
        vbtn.pack(fill="x", padx=8, pady=(0, 8))
        self.video_import_btn = tk.Button(vbtn, text="📥 Import Video", bg="#2563EB", fg="white", font=("Segoe UI", 9, "bold"), relief="flat", padx=10, pady=6, command=self.import_video)
        self.video_import_btn.pack(side="left", padx=(0, 6))
        self.video_toggle_btn = tk.Button(vbtn, text="▶ Phát Video", bg="#22C55E", fg="white", font=("Segoe UI", 9, "bold"), relief="flat", padx=12, pady=6, command=self.toggle_video_playback)
        self.video_toggle_btn.pack(side="left", padx=(0, 6))
        tk.Button(vbtn, text="⏮ Trước", bg="#334155", fg="white", font=("Segoe UI", 9, "bold"), relief="flat", padx=8, pady=6, command=self.previous_video).pack(side="left", padx=(0, 6))
        tk.Button(vbtn, text="⏭ Kế tiếp", bg="#334155", fg="white", font=("Segoe UI", 9, "bold"), relief="flat", padx=8, pady=6, command=self.next_video).pack(side="left", padx=(0, 6))
        tk.Button(vbtn, text="⏹ Dừng Video", bg="#DC2626", fg="white", font=("Segoe UI", 9, "bold"), relief="flat", padx=12, pady=6, command=self.stop_video).pack(side="left")
        tk.Label(
            video_box,
            text="Tiếng video phát qua loa mặc định Windows",
            font=("Segoe UI", 8),
            bg="#0F172A",
            fg="#94A3B8",
            anchor="w",
        ).pack(fill="x", padx=8)
        self.refresh_video_playlist_ui()
        right = tk.Frame(main, bg="#1E293B", width=340)
        right.pack(side="right", fill="y")
        right.pack_propagate(False)
        tk.Label(right, text="🎛️  ĐIỀU KHIỂN", font=("Segoe UI", 12, "bold"), bg="#1E293B", fg="white").pack(pady=(14, 8))
        self.now_playing = tk.Label(right, text="Chưa phát - Bấm ▶ PHÁT", font=("Segoe UI", 10), bg="#1E293B", fg="#FDE68A", wraplength=300, justify="center")
        self.now_playing.pack(padx=12, pady=4)
        ctrl = tk.Frame(right, bg="#1E293B")
        ctrl.pack(pady=10)
        tk.Button(ctrl, text="⏮", font=("Segoe UI", 16), bg="#334155", fg="white", width=3, relief="flat", command=self.prev_track).grid(row=0, column=0, padx=4)
        self.play_btn = tk.Button(ctrl, text="▶ PHÁT", font=("Segoe UI", 11, "bold"), bg="#22C55E", fg="white", width=10, relief="flat", command=self.toggle_play)
        self.play_btn.grid(row=0, column=1, padx=4)
        tk.Button(ctrl, text="⏭", font=("Segoe UI", 16), bg="#334155", fg="white", width=3, relief="flat", command=self.next_track).grid(row=0, column=2, padx=4)
        row2 = tk.Frame(right, bg="#1E293B")
        row2.pack(pady=2)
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
        vol_box.pack(fill="x", padx=12, pady=(14, 6))
        tk.Label(vol_box, text="🔊  ÂM LƯỢNG", font=("Segoe UI", 10, "bold"), bg="#0F172A", fg="white").pack(pady=(10, 2))
        self.volume_label = tk.Label(vol_box, text="50%", font=("Segoe UI", 28, "bold"), bg="#0F172A", fg="#22C55E")
        self.volume_label.pack()
        self.volume_slider = tk.Scale(vol_box, from_=0, to=100, orient="horizontal", length=260, bg="#0F172A", fg="white", troughcolor="#334155", highlightthickness=0, resolution=5, command=lambda v: self.set_volume(int(float(v)), from_slider=True))
        self.volume_slider.pack(padx=10, pady=4)
        vbtn2 = tk.Frame(vol_box, bg="#0F172A")
        vbtn2.pack(pady=(0, 10))
        tk.Button(vbtn2, text="− 5%", font=("Segoe UI", 10, "bold"), bg="#334155", fg="white", width=13, relief="flat", command=lambda: self.change_volume(-5)).pack(side="left", padx=4)
        tk.Button(vbtn2, text="+ 5%", font=("Segoe UI", 10, "bold"), bg="#3B82F6", fg="white", width=13, relief="flat", command=lambda: self.change_volume(5)).pack(side="left", padx=4)
        tk.Button(vol_box, text="🔇 Tắt tiếng (M)", bg="#475569", fg="white", font=("Segoe UI", 8), relief="flat", command=self.mute_toggle).pack(pady=(0, 10))
        dl_box = tk.Frame(right, bg="#1E293B")
        dl_box.pack(fill="x", padx=12, pady=8)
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
        self.download_label = tk.Label(dl_box, text="", font=("Segoe UI", 8), bg="#1E293B", fg="#94A3B8", wraplength=300)
        self.download_label.pack(fill="x")
        footer = tk.Frame(self.root, bg="#0F172A")
        footer.pack(fill="x", padx=16, pady=(0, 10))
        tk.Label(
            footer,
            text=(
                "← / →: Đổi bài  •  ↑ / ↓: Âm lượng ±5%  •  Space: "
                "Phát / Tạm dừng nhạc  •  S: Dừng nhạc  •  M: Tắt tiếng  •  "
                "Esc: Dừng video  •  1-6: Chọn session"
            ),
            font=("Segoe UI", 8),
            bg="#0F172A",
            fg="#64748B",
            anchor="w",
        ).pack(fill="x")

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

    def switch_session(self, key):
        if self.playback_controller.is_active:
            try:
                self.playback_controller.stop()
            except Exception:
                pass
            try:
                self.play_btn.config(text="▶ PHÁT", bg="#22C55E")
            except Exception:
                pass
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
        self.visible_track_indices = [
            index for index, path in enumerate(files) if path is not None
        ]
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
            return SESSIONS[session_key]["tracks"][track_index]["title"]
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
            if self.playback_controller.is_active:
                try:
                    self.playback_controller.stop()
                except Exception:
                    pass
                try:
                    self.play_btn.config(text="▶ PHÁT", bg="#22C55E")
                except Exception:
                    pass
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
        if self.video_audio_service.available:
            try:
                self.video_audio_service.set_volume(vol / 100.0)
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
        self.play_btn.config(text="▶ PHÁT", bg="#22C55E")
        self.now_playing.config(text="Nhạc bị dừng sớm. Không tự chuyển bài.")
        details = f"MCI báo trạng thái '{mode}' sau {elapsed:.1f} giây."
        self.set_status("Nhạc bị dừng sớm - không tự chuyển bài", "#EF4444")
        if stop_error:
            details += f"\nKhông thể đóng thiết bị âm thanh: {stop_error}"
        messagebox.showerror("Lỗi phát nhạc", details)

    def _on_playback_error(self, error):
        self.set_status(f"Không thể kiểm tra trạng thái nhạc: {error}", "#EF4444")

    def _on_track_finished(self):
        self.play_btn.config(text="▶ PHÁT", bg="#22C55E")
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
        if (
            self._video_starting
            or self.video_controller.is_playing
            or self.video_controller.is_paused
        ):
            self.stop_video()
        if not self.audio_service.available:
            messagebox.showwarning("Thiếu audio", "Máy này không phát được nhạc bằng MCI.")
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
            self.play_btn.config(text="⏸ TẠM DỪNG", bg="#F59E0B")
            self.now_playing.config(text=f"▶ Đang phát: {track_title}\n{info['name']}")
            self.set_status(f"Đang phát • {info['short']} • Vol {self.volume}%", "#22C55E")
        except Exception as error:
            messagebox.showerror("Lỗi phát nhạc", str(error))

    def toggle_play(self):
        if (
            self._video_starting
            or self.video_controller.is_playing
            or self.video_controller.is_paused
        ):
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
            self.play_btn.config(text="⏸ TẠM DỪNG", bg="#F59E0B")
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
            self.play_btn.config(text="▶ TIẾP TỤC", bg="#22C55E")
            self.set_status("Tạm dừng nhạc", "#F59E0B")

    def stop_music(self):
        if self.audio_service.available:
            try:
                self.playback_controller.stop()
            except Exception:
                pass
        self.play_btn.config(text="▶ PHÁT", bg="#22C55E")
        self.now_playing.config(text="Đã dừng nhạc")
        self.set_status("Đã dừng nhạc", "#94A3B8")

    def next_track(self):
        if self.playback_controller.is_active:
            try:
                self.playback_controller.stop()
            except Exception:
                pass
            try:
                self.play_btn.config(text="▶ PHÁT", bg="#22C55E")
            except Exception:
                pass
        if self._move_track_selection(1) is not None:
            self._update_track_selection_label()

    def prev_track(self):
        if self.playback_controller.is_active:
            try:
                self.playback_controller.stop()
            except Exception:
                pass
            try:
                self.play_btn.config(text="▶ PHÁT", bg="#22C55E")
            except Exception:
                pass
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

        try:
            self.music_library.replace_track_file(
                self.current_session,
                self.current_track_idx,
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
        total = len(SESSIONS[key]["tracks"])
        minutes = session_duration_seconds(self.local_durations[key]) / 60
        failed_count = len(result.failed_tracks)

        if result.successful_tracks == total and not failed_count:
            self.download_label.config(
                text=f"✓ Đã tải {result.successful_tracks}/{total} bài • {minutes:.1f} phút"
            )
            self.set_status(f"Tải xong • {minutes:.1f} phút nhạc", "#22C55E")
            if show_popup:
                messagebox.showinfo(
                    "Xong!",
                    f"Đã tải {result.successful_tracks}/{total} bài, "
                    f"tổng {minutes:.1f} phút: {SESSIONS[key]['name']}",
                )
            return

        if result.successful_tracks:
            self.download_label.config(
                text=f"Đã tải {result.successful_tracks}/{total} bài • "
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
                    f"{result.successful_tracks}/{total} bài.\n"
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
            is_video_active = (
                self.video_controller.is_playing
                or self.video_controller.is_paused
                or self._video_starting
            )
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
        if self._video_starting:
            return
        if self.video_controller.is_playing:
            try:
                if self.video_audio_path:
                    self.video_audio_service.pause()
                self.video_controller.pause()
            except Exception as error:
                messagebox.showerror("Không thể tạm dừng video", str(error))
                return
            self.video_toggle_btn.config(text="▶ Tiếp tục Video", bg="#22C55E")
            self.set_status("Video đang tạm dừng", "#F59E0B")
            return
        if self.video_controller.is_paused:
            try:
                if self.video_audio_path:
                    self.video_audio_service.unpause()
                self.video_controller.resume()
            except Exception as error:
                messagebox.showerror("Không thể tiếp tục video", str(error))
                return
            self.video_toggle_btn.config(text="⏸ Tạm dừng Video", bg="#F59E0B")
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
        if not self.video_service.ffmpeg_path:
            messagebox.showwarning(
                "Thiếu ffmpeg",
                "Không tìm thấy ffmpeg để giải mã video.",
            )
            return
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
        self._video_start_request += 1
        request = self._video_start_request
        self._video_starting = True
        self.video_toggle_btn.config(
            text="⏳ Chuẩn bị video...",
            state=tk.DISABLED,
        )
        self.set_status("Đang chuẩn bị âm thanh video...", "#3B82F6")
        threading.Thread(
            target=self._prepare_video,
            args=(request, path),
            daemon=True,
        ).start()

    def _prepare_video(self, request: int, path: str):
        audio_path = None
        error = None
        try:
            audio_path = self.video_service.extract_audio(path)
        except Exception as failure:
            error = failure
        try:
            self.root.after(
                0,
                lambda: self._on_video_prepared(
                    request,
                    path,
                    audio_path,
                    error,
                ),
            )
        except tk.TclError:
            self._remove_video_audio_file(audio_path)

    def _on_video_prepared(self, request, path, audio_path, error):
        if request != self._video_start_request or not self._video_starting:
            self._remove_video_audio_file(audio_path)
            return
        self._video_starting = False
        self.video_toggle_btn.config(state=tk.NORMAL)
        if error is not None:
            self.stop_video()
            messagebox.showerror(
                "Không thể chuẩn bị video",
                f"Không trích xuất được âm thanh video:\n{error}",
            )
            return
        if audio_path and not self.video_audio_service.available:
            self._remove_video_audio_file(audio_path)
            self.stop_video()
            messagebox.showerror(
                "Không phát được tiếng video",
                "Windows MCI không khả dụng để phát tiếng video.",
            )
            return

        try:
            if self.playback_controller.is_playing:
                self.playback_controller.pause()
                self._music_paused_for_video = True
                self.play_btn.config(text="▶ TIẾP TỤC", bg="#22C55E")
            projector_ready = self._show_projector_window()
            self.video_audio_path = audio_path
            if audio_path:
                self.video_audio_service.load(audio_path)
                self.video_audio_service.set_volume(self.volume / 100.0)
            self.video_controller.start(path)
            if audio_path:
                self.video_audio_service.play()
        except Exception as failure:
            self.stop_video()
            messagebox.showerror(
                "Không thể phát video",
                str(failure),
            )
            return

        self.current_video_path = path
        self.video_toggle_btn.config(text="⏸ Tạm dừng Video", bg="#F59E0B")
        if projector_ready:
            status = "Đang chiếu lên màn hình thứ hai"
        else:
            status = "Đang phát trong app"
        self.set_status(
            status + " • tiếng ra loa mặc định Windows",
            "#3B82F6",
        )
        if audio_path is None:
            messagebox.showwarning(
                "Video không có tiếng",
                "Video không có luồng âm thanh; hình vẫn được phát.",
            )

    def _show_projector_window(self):
        if self.projector_window is not None:
            try:
                if self.projector_window.winfo_exists():
                    return True
            except tk.TclError:
                pass

        bounds = get_secondary_display_geometry()
        if bounds is None:
            self.projector_window = None
            self.projector_label = None
            self.projector_bounds = None
            messagebox.showwarning(
                "Không tìm thấy máy chiếu",
                "Không phát hiện màn hình thứ hai. Video vẫn hiện trong cửa sổ app.",
            )
            return False

        x, y, width, height = bounds
        try:
            window = tk.Toplevel(self.root)
            window.configure(bg="black")
            window.geometry(f"{width}x{height}{x:+d}{y:+d}")
            window.update_idletasks()
            window.attributes("-fullscreen", True)
            label = tk.Label(window, bg="black")
            label.pack(fill="both", expand=True)
            window.bind(
                "<Escape>",
                lambda event: self._run_shortcut(self.stop_video),
            )
            window.bind("<space>", self._on_space_key)
            self._bind_arrow_shortcuts(window)
            window.protocol("WM_DELETE_WINDOW", self._close_projector_window)
        except tk.TclError as error:
            messagebox.showwarning(
                "Không mở được màn chiếu",
                f"Video sẽ tiếp tục trong cửa sổ app:\n{error}",
            )
            return False

        self.projector_window = window
        self.projector_label = label
        self.projector_bounds = bounds
        return True

    def _close_projector_window(self):
        window = self.projector_window
        self.projector_window = None
        self.projector_label = None
        self.projector_bounds = None
        if window is not None:
            try:
                window.destroy()
            except tk.TclError:
                pass

    def _render_video_frame(self, frame):
        try:
            image = tk.PhotoImage(data=frame, format="PPM")
            preview = image.subsample(2, 2)
            self.video_label.config(image=preview, text="")
            self.video_label.image = preview
            if self.projector_label is not None:
                self.projector_label.config(image=image)
                self.projector_label.image = image
        except tk.TclError:
            self.stop_video()

    def _on_video_decode_error(self):
        self.stop_video()
        messagebox.showwarning(
            "Không mở được video",
            "File video bị lỗi hoặc định dạng không được hỗ trợ.",
        )

    def _on_video_finished(self):
        self.stop_video()
        self.video_label.config(image="", text="Video đã kết thúc")
        self.video_label.image = None
        self.set_status("Video kết thúc • bấm Kế tiếp để phát video sau", "#22C55E")

    def _remove_video_audio_file(self, path):
        if path and os.path.exists(path):
            try:
                os.remove(path)
            except OSError as error:
                messagebox.showwarning(
                    "Không xóa được tệp tạm",
                    f"Không thể xóa âm thanh tạm:\n{error}",
                )

    def stop_video(self, resume_music=True):
        self._video_start_request += 1
        self._video_starting = False
        self.video_controller.stop()
        try:
            self.video_audio_service.stop()
        except Exception as error:
            messagebox.showwarning("Không thể dừng tiếng video", str(error))
        self._remove_video_audio_file(self.video_audio_path)
        self.video_audio_path = None
        self._close_projector_window()
        try:
            self.video_label.config(image="", text="⏹ Video đã dừng")
            self.video_label.image = None
            self.video_toggle_btn.config(
                text="▶ Phát Video",
                bg="#22C55E",
                state=tk.NORMAL,
            )
        except tk.TclError:
            pass
        if resume_music and self._music_paused_for_video:
            if self.playback_controller.is_paused:
                try:
                    self.playback_controller.resume()
                    self.play_btn.config(text="⏸ DỪNG", bg="#F59E0B")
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

