"""Tkinter window and view adapters for YEP Music Controller."""

import os
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
from typing import Optional

from controllers.download_controller import DownloadController
from controllers.playback_controller import PlaybackController
from controllers.video_controller import VideoPlaybackController
from config import MUSIC_DIR
from domain import SESSIONS, session_duration_seconds
from services.audio_service import AudioPlayer, MciAudioService
from services.music_download_service import (
    DownloadResult,
    MusicDownloader,
    MusicDownloadService,
)
from services.music_library import MusicLibrary, MusicLibraryPort
from services.video_service import (
    VideoPlaybackService,
    VideoPlayer,
    get_ffmpeg_path,
)

os.environ["PYTHONWARNINGS"] = "ignore"


class MainWindow:
    def __init__(
        self,
        root,
        audio_service: Optional[AudioPlayer] = None,
        music_library: Optional[MusicLibraryPort] = None,
        downloader: Optional[MusicDownloader] = None,
        video_service: Optional[VideoPlayer] = None,
    ):
        self.root = root
        self.audio_service = audio_service if audio_service is not None else MciAudioService()
        self.music_library = (
            music_library if music_library is not None else MusicLibrary(MUSIC_DIR)
        )
        self.downloader = (
            downloader
            if downloader is not None
            else MusicDownloadService(self.music_library)
        )
        self.video_service = (
            video_service if video_service is not None else VideoPlaybackService()
        )
        self.video_controller = VideoPlaybackController(
            self.video_service,
            self.root.after,
            self._render_video_frame,
            self._on_video_decode_error,
        )
        self.root.title("YEP 2026 - Music Controller")
        self.root.geometry("1080x760")
        self.root.configure(bg="#0F172A")
        self.root.minsize(950, 680)
        self.current_session = "khai_mac"
        self.current_track_idx = 0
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
        vbtn = tk.Frame(video_box, bg="#0F172A")
        vbtn.pack(fill="x", padx=8, pady=(0, 8))
        tk.Button(vbtn, text="▶ Mở Video", bg="#2563EB", fg="white", font=("Segoe UI", 9, "bold"), relief="flat", padx=12, pady=6, command=self.open_video).pack(side="left", padx=(0, 6))
        tk.Button(vbtn, text="⏹ Dừng Video", bg="#DC2626", fg="white", font=("Segoe UI", 9, "bold"), relief="flat", padx=12, pady=6, command=self.stop_video).pack(side="left")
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
        tk.Button(row2, text="⏸ TẠM DỪNG", font=("Segoe UI", 9, "bold"), bg="#F59E0B", fg="white", width=12, relief="flat", command=self.pause_music).pack(side="left", padx=4)
        tk.Button(row2, text="⏹ DỪNG NHẠC", font=("Segoe UI", 9, "bold"), bg="#EF4444", fg="white", width=12, relief="flat", command=self.stop_music).pack(side="left", padx=4)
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
        tk.Button(dl_box, text="⬇ Tải TẤT CẢ 6 Session", font=("Segoe UI", 9, "bold"), bg="#7C3AED", fg="white", relief="flat", pady=6, command=self.download_all).pack(fill="x", pady=3)
        self.download_progress = ttk.Progressbar(dl_box, mode="indeterminate")
        self.download_progress.pack(fill="x", pady=4)
        self.download_label = tk.Label(dl_box, text="", font=("Segoe UI", 8), bg="#1E293B", fg="#94A3B8", wraplength=300)
        self.download_label.pack(fill="x")
        footer = tk.Frame(self.root, bg="#0F172A")
        footer.pack(fill="x", padx=16, pady=(0, 10))
        tk.Label(footer, text="Chỉ nút ▶ PHÁT mới phát nhạc - Đổi bài / Đổi session không tự phát  •  ↑ / ↓: Volume  •  Space: Phát / Dừng  •  Esc: Dừng Video  •  1-6: Đổi Session", font=("Segoe UI", 8), bg="#0F172A", fg="#64748B", anchor="w").pack(fill="x")

    def bind_keys(self):
        self.root.bind("<Up>", lambda e: self.change_volume(5))
        self.root.bind("<Down>", lambda e: self.change_volume(-5))
        self.root.bind("<plus>", lambda e: self.change_volume(5))
        self.root.bind("<KP_Add>", lambda e: self.change_volume(5))
        self.root.bind("<minus>", lambda e: self.change_volume(-5))
        self.root.bind("<KP_Subtract>", lambda e: self.change_volume(-5))
        self.root.bind("<F11>", lambda e: self.change_volume(-5))
        self.root.bind("<F12>", lambda e: self.change_volume(5))
        self.root.bind("<space>", lambda e: self.toggle_play())
        self.root.bind("<s>", lambda e: self.stop_music())
        self.root.bind("<S>", lambda e: self.stop_music())
        self.root.bind("<Escape>", lambda e: self.stop_video())
        self.root.bind("<m>", lambda e: self.mute_toggle())
        self.root.bind("<M>", lambda e: self.mute_toggle())
        self.root.bind("1", lambda e: self.switch_session("khai_mac"))
        self.root.bind("2", lambda e: self.switch_session("trao_thuong"))
        self.root.bind("3", lambda e: self.switch_session("game1"))
        self.root.bind("4", lambda e: self.switch_session("game2"))
        self.root.bind("5", lambda e: self.switch_session("quay_thuong"))
        self.root.bind("6", lambda e: self.switch_session("khai_tiec"))
        self.root.bind("<Right>", lambda e: self.next_track())
        self.root.bind("<Left>", lambda e: self.prev_track())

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
        total_duration = sum(duration or 0 for duration in self.local_durations[self.current_session])
        self.session_title.config(
            text=f"{info['name']}  •  {total_duration / 60:.1f} / 15-30 phút"
        )
        for k, btn in self.session_buttons.items():
            if k == self.current_session:
                btn.config(bg=SESSIONS[k]["color"], fg="white")
            else:
                btn.config(bg="#1E293B", fg="#CBD5E1")
        self.track_listbox.delete(0, tk.END)
        for i, t in enumerate(info["tracks"]):
            duration = self.local_durations[self.current_session][i]
            title = self.get_track_title(self.current_session, i)
            duration_text = f"{duration / 60:.1f} phút" if duration is not None else t["dur"]
            self.track_listbox.insert(tk.END, f"{i+1}. {title}  ({duration_text})")
        self.track_listbox.select_set(0)
        self.track_listbox.activate(0)

    def get_track_title(self, session_key, track_index):
        files = self.local_files.get(session_key, [])
        path = files[track_index] if track_index < len(files) else None
        if not path:
            return SESSIONS[session_key]["tracks"][track_index]["title"]
        filename = os.path.splitext(os.path.basename(path))[0]
        prefix, separator, title = filename.partition("_")
        return title if separator and prefix.isdigit() else filename

    def on_track_select(self, event):
        sel = self.track_listbox.curselection()
        if sel:
            if self.playback_controller.is_active:
                try:
                    self.playback_controller.stop()
                except Exception:
                    pass
                try:
                    self.play_btn.config(text="▶ PHÁT", bg="#22C55E")
                except Exception:
                    pass
            self.current_track_idx = sel[0]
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
        info = SESSIONS[self.current_session]
        self.current_track_idx = (self.current_track_idx + 1) % len(info["tracks"])
        self.track_listbox.select_clear(0, tk.END)
        self.track_listbox.select_set(self.current_track_idx)
        next_title = self.get_track_title(self.current_session, self.current_track_idx)
        self.now_playing.config(
            text=f"Đã hết bài. Tiếp theo: {next_title}\nBấm ▶ PHÁT để phát"
        )
        self.set_status("Đã hết bài - Bấm PHÁT để phát bài tiếp", "#F59E0B")

    def play_current(self):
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
            self.play_btn.config(text="⏸ DỪNG", bg="#F59E0B")
            self.now_playing.config(text=f"▶ Đang phát: {track_title}\n{info['name']}")
            self.set_status(f"Đang phát • {info['short']} • Vol {self.volume}%", "#22C55E")
        except Exception as error:
            messagebox.showerror("Lỗi phát nhạc", str(error))

    def toggle_play(self):
        if self.playback_controller.is_paused:
            try:
                self.playback_controller.resume()
            except Exception as error:
                messagebox.showerror("Lỗi tiếp tục phát", str(error))
                return
            self.play_btn.config(text="⏸ DỪNG", bg="#F59E0B")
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
        info = SESSIONS[self.current_session]
        self.current_track_idx = (self.current_track_idx + 1) % len(info["tracks"])
        self.track_listbox.select_clear(0, tk.END)
        self.track_listbox.select_set(self.current_track_idx)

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
        info = SESSIONS[self.current_session]
        self.current_track_idx = (self.current_track_idx - 1) % len(info["tracks"])
        self.track_listbox.select_clear(0, tk.END)
        self.track_listbox.select_set(self.current_track_idx)

    def download_current_session(self):
        self.download_controller.download_session(self.current_session)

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

        if result.successful_tracks == total:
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

    def open_video(self):
        path = filedialog.askopenfilename(title="Chọn video nền", filetypes=[("Video", "*.mp4 *.mov *.mkv *.avi"), ("All", "*.*")])
        if not path:
            return
        self.play_video(path)

    def play_video(self, path):
        if not self.video_service.ffmpeg_path:
            messagebox.showwarning("Thiếu ffmpeg", "Không tìm thấy ffmpeg để giải mã video.")
            return
        if not path or not os.path.exists(path):
            messagebox.showwarning("Không thấy video", f"Không tìm thấy file:\n{path}")
            return
        self.stop_video()
        try:
            self.video_controller.start(path)
        except OSError as e:
            messagebox.showwarning("Không mở được video", f"Không khởi chạy được ffmpeg:\n{e}")
            return
        self.set_status("Đang chiếu video nền", "#3B82F6")

    def _render_video_frame(self, frame):
        try:
            image = tk.PhotoImage(data=frame, format="PPM")
            self.video_label.config(image=image, text="")
            self.video_label.image = image
        except tk.TclError:
            self.stop_video()

    def _on_video_decode_error(self):
        self.stop_video()
        messagebox.showwarning(
            "Không mở được video",
            "File video bị lỗi hoặc định dạng không được hỗ trợ.",
        )

    def stop_video(self):
        self.video_controller.stop()
        try:
            self.video_label.config(image="", text="⏹ Video đã dừng")
            self.video_label.image = None
        except Exception:
            pass
        self.set_status("Đã dừng VIDEO", "#EF4444")

    def set_status(self, text, color="#22C55E"):
        try:
            self.status_label.config(text="● " + text, fg=color)
        except Exception:
            pass

