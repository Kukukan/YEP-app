"""Tkinter window and view adapters for YEP Music Controller."""

import os
import tkinter as tk
from tkinter import messagebox, filedialog
from typing import Callable, Optional

from controllers.download_controller import DownloadController, DownloadView
from controllers.media_playback_controller import MediaPlaybackController
from controllers.music_library_scan_controller import MusicLibraryScanController
from controllers.playback_controller import PlaybackController
from domain import SESSIONS
from services.audio_service import AudioPlayer
from services.display_service import get_secondary_display_geometry
from services.media_volume_service import MediaVolumeService, VolumeSection
from services.music_library import MusicLibraryPort, get_file_track_index
from services.media_library_watcher import MediaLibraryWatcher
from services.video_renderer import ProjectorRenderer
from services.video_library import VideoLibraryPort
from ui.components.control_panel import ControlPanel
from ui.components.footer_panel import FooterPanel
from ui.components.media_panel import MediaPanel
from ui.components.top_panel import TopPanel
from ui.download_view import DownloadPanelView
from ui.keyboard_shortcuts import bind_keyboard_shortcuts
from ui.music_playlist_view import MusicPlaylistView
from ui.video_state_view import (
    present_video_state,
    set_replay_button,
    set_video_button,
    show_preview_video,
)


class MainWindow:
    NOW_PLAYING_TITLE_LIMIT = 84
    VIDEO_ACTIVE_STATES = frozenset(
        ("starting", "restarting", "playing", "paused")
    )
    MEDIA_POLL_INTERVAL_MS = 1500

    def __init__(
        self,
        root,
        audio_service: AudioPlayer,
        music_library: MusicLibraryPort,
        projector_renderer: ProjectorRenderer,
        video_library: VideoLibraryPort,
        volume_service: MediaVolumeService,
        download_controller_factory: Callable[[DownloadView], DownloadController],
    ):
        self.root = root
        self.audio_service = audio_service
        self.music_library = music_library
        self.projector_renderer = projector_renderer
        self.video_library = video_library
        self.volume_service = volume_service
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
        self._active_video_path: Optional[str] = None
        self.video_state = "selected" if self.current_video_path else "idle"
        self.playlist_replay_enabled = False
        self.video_replay_paths = set()
        self._video_generation = 0
        self._video_replay_callback = None
        self._music_control_text = "Chưa phát nhạc - Bấm ▶ PHÁT NHẠC"
        self.playback_controller = PlaybackController(
            self.audio_service,
            self.root.after,
            self._on_track_finished,
            self._on_playback_stopped_early,
            self._on_playback_error,
            volume_provider=lambda: self.music_volume / 100.0,
        )
        self.media_playback_controller = MediaPlaybackController(
            self.playback_controller,
            self.projector_renderer,
            self.volume_service,
        )
        self.local_files = {}
        self.local_durations = {}
        self._closed = False
        for key in SESSIONS:
            self.local_files[key] = []
            self.local_durations[key] = []
        self._music_fingerprint = None
        self._video_fingerprint = self.video_library.fingerprint()
        self.music_library_scan_controller = MusicLibraryScanController(
            self.music_library,
            SESSIONS,
            self.root.after,
            self.root.after_cancel,
            self._apply_music_scan,
            self._on_music_scan_error,
            self._on_music_scan_complete,
            lambda: self._closed,
        )
        self.build_ui()
        self.music_playlist_view = MusicPlaylistView(
            self.session_title,
            self.session_buttons,
            self.track_listbox,
            SESSIONS,
        )
        self.download_view = DownloadPanelView(
            self.download_label,
            self.download_progress,
            SESSIONS,
            lambda: (self.local_files, self.local_durations),
            self._on_download_library_updated,
            self.set_status,
        )
        self.download_controller = download_controller_factory(
            self.download_view
        )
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

    def build_ui(self):
        self.root.grid_rowconfigure(2, weight=1)
        self.root.grid_columnconfigure(0, weight=1)

        self.top_panel = TopPanel(self.root, SESSIONS, self.switch_session)
        self.top_panel.grid(
            row=0,
            column=0,
            rowspan=2,
            sticky="nsew",
        )
        self.status_label = self.top_panel.status_label
        self.session_buttons = self.top_panel.session_buttons

        main = tk.Frame(self.root, bg="#0F172A")
        main.grid(row=2, column=0, sticky="nsew", padx=16, pady=5)
        main.grid_rowconfigure(0, weight=1)
        main.grid_columnconfigure(0, weight=68, uniform="main")
        main.grid_columnconfigure(1, weight=32, minsize=360, uniform="main")

        self.media_panel = MediaPanel(
            main,
            on_track_select=self.on_track_select,
            on_video_select=self.on_video_select,
            on_section_select=self._select_volume_section,
            on_import_video=self.import_video,
            on_video_toggle=self.toggle_video_playback,
            on_previous_video=self.previous_video,
            on_next_video=self.next_video,
            on_stop_video=self.stop_video,
            on_video_replay_toggle=self.toggle_video_replay,
        )
        self.media_panel.grid(
            row=0,
            column=0,
            sticky="nsew",
            padx=(0, 8),
        )
        self.session_title = self.media_panel.session_title
        self.track_listbox = self.media_panel.track_listbox
        self.video_preview_host = self.media_panel.video_preview_host
        self.video_label = self.media_panel.video_label
        self.video_listbox = self.media_panel.video_listbox
        self.video_import_btn = self.media_panel.video_import_btn
        self.video_toggle_btn = self.media_panel.video_toggle_btn
        self.video_replay_btn = self.media_panel.video_replay_btn

        self.control_panel = ControlPanel(
            main,
            initial_status=self._music_control_text,
            on_previous_track=self.prev_track,
            on_toggle_play=self.toggle_play,
            on_next_track=self.next_track,
            on_stop_music=self.stop_music,
            on_playlist_replay=self.toggle_playlist_replay,
            on_volume_change=lambda value: self.set_volume(int(float(value))),
            on_volume_delta=self.change_volume,
            on_mute_toggle=self.mute_toggle,
            on_download_session=self.download_current_session,
            on_replace_track=self.replace_selected_track,
            on_download_all=self.download_all,
        )
        self.control_panel.grid(row=0, column=1, sticky="nsew")
        self.now_playing = self.control_panel.now_playing
        self.play_btn = self.control_panel.play_btn
        self.playlist_replay_btn = self.control_panel.playlist_replay_btn
        self.volume_title_label = self.control_panel.volume_title_label
        self.volume_label = self.control_panel.volume_label
        self.volume_slider = self.control_panel.volume_slider
        download_panel = self.control_panel.download_panel
        self.download_session_btn = download_panel.download_session_btn
        self.replace_track_btn = download_panel.replace_track_btn
        self.download_all_btn = download_panel.download_all_btn
        self.download_progress = download_panel.download_progress
        self.download_label = download_panel.download_label

        self.footer_panel = FooterPanel(self.root)
        self.footer_panel.grid(
            row=3,
            column=0,
            sticky="ew",
            padx=16,
            pady=(0, 8),
        )
        self.footer_label = self.footer_panel.footer_label
        self.control_panel.bind("<Configure>", self._update_control_wraplengths)
        self.refresh_video_playlist_ui()
        self._present_video_state()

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
        bind_keyboard_shortcuts(
            self.root,
            (
                self.track_listbox,
                self.video_listbox,
                self.volume_slider,
            ),
            shortcuts,
        )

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
        self.music_library_scan_controller.start()

    def _on_music_scan_error(self, error):
        if not self._closed:
            self.set_status(f"Không thể quét thư viện nhạc: {error}", "#EF4444")

    def _on_music_scan_complete(self):
        if not self._closed:
            self._media_watcher.start()

    def _apply_music_scan(self, files, durations, fingerprint=None):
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
        section = self._active_volume_section()
        if section == "video":
            self.video_volume = value
        else:
            self.music_volume = value

    @property
    def music_volume(self):
        return self.volume_service.get_volume("music")

    @music_volume.setter
    def music_volume(self, value):
        self.volume_service.set_volume("music", value)

    @property
    def video_volume(self):
        return self.volume_service.get_volume("video")

    @video_volume.setter
    def video_volume(self, value):
        self.volume_service.set_volume("video", value)

    def _active_volume_section(self):
        return self.volume_service.active_section

    def _get_section_volume(self, section: VolumeSection):
        return self.volume_service.get_volume(section)

    def _select_volume_section(self, section: VolumeSection):
        if section == self._active_volume_section():
            return
        self.volume_service.select_section(section)
        self._refresh_volume_ui()
        self._refresh_control_panel_text()

    def _set_music_control_text(self, text):
        self._music_control_text = text
        if self._active_volume_section() == "music" and hasattr(
            self,
            "now_playing",
        ):
            self.now_playing.config(text=text)

    def _current_music_control_text(self, paused=False):
        title = self._format_now_playing_title(
            self.get_track_title(self.current_session, self.current_track_idx)
        )
        session_name = SESSIONS[self.current_session]["name"]
        if paused:
            return f"Nhạc đang tạm dừng: {title}\n{session_name}"
        return f"▶ Nhạc: {title}\n{session_name}"

    def _refresh_control_panel_text(self):
        if not hasattr(self, "now_playing"):
            return
        if self._active_volume_section() == "music":
            text = getattr(
                self,
                "_music_control_text",
                "Chưa phát nhạc - Bấm ▶ PHÁT NHẠC",
            )
        else:
            active_filename = (
                os.path.basename(self._active_video_path)
                if self._active_video_path
                else ""
            )
            filename = (
                os.path.basename(self.current_video_path)
                if self.current_video_path
                else ""
            )
            if self.video_state == "playing":
                text = f"Đang phát VIDEO:\n{active_filename or filename}"
            elif self.video_state == "paused":
                text = f"VIDEO đang tạm dừng:\n{active_filename or filename}"
            elif self.video_state in ("starting", "restarting"):
                text = f"Đang mở VIDEO:\n{filename}"
            elif self.video_state == "stopped":
                text = f"VIDEO đã dừng:\n{filename}"
            elif self.video_state == "ended":
                text = f"VIDEO đã kết thúc:\n{filename}"
            elif self.video_state == "error":
                text = f"Không thể phát VIDEO:\n{filename}"
            elif filename:
                text = (
                    f"Đã chọn VIDEO:\n{filename}\n"
                    "Dùng nút Phát Video bên trái"
                )
            else:
                text = "Chưa chọn video"
            if (
                self.video_state in ("playing", "paused")
                and active_filename
                and filename
                and active_filename != filename
            ):
                text += f"\nĐã chọn VIDEO:\n{filename}"
        self.now_playing.config(text=text)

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
            self._updating_volume_ui = True
            try:
                self.volume_slider.set(volume)
            finally:
                self._updating_volume_ui = False
        except Exception:
            pass

    def _set_music_button(self, text, color):
        self.play_btn.config(text=text, bg=color)

    def _set_video_button(self, text, color, state=tk.NORMAL):
        set_video_button(self.video_toggle_btn, text, color, state)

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
        set_replay_button(
            self.video_replay_btn,
            self._is_current_video_replay_enabled(),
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
            self._active_video_path = None
            self.video_state = "ended"
            self._present_video_state()
            self._resume_music_paused_for_video()
            self._select_volume_section("music")
            self.set_status("Video đã kết thúc", "#22C55E")

    def _present_video_state(self, detail=None):
        present_video_state(
            self.video_label,
            self.video_toggle_btn,
            self.video_state,
            self.current_video_path,
            self._active_video_path,
            detail,
            self._refresh_control_panel_text,
        )

    def _show_preview_video(self):
        show_preview_video(self.video_label, self._refresh_control_panel_text)

    def _resume_music_paused_for_video(self):
        try:
            resumed = self.media_playback_controller.resume_music_after_video()
        except Exception as error:
            messagebox.showerror("Không thể tiếp tục nhạc nền", str(error))
            return
        if not resumed:
            return

        self._set_music_button("⏸ TẠM DỪNG NHẠC", "#F59E0B")
        self._set_music_control_text(self._current_music_control_text())

    def _finish_video_terminal_state(
        self,
        state,
        detail=None,
        select_music_section=True,
    ):
        self.video_state = state
        self._present_video_state(detail)
        self._resume_music_paused_for_video()
        if select_music_section:
            self._select_volume_section("music")

    def _stop_active_music(self):
        self.media_playback_controller.cancel_music_resume()
        if not self.playback_controller.is_active:
            return
        try:
            self.playback_controller.stop()
        except Exception:
            pass
        try:
            self._set_music_button("▶ PHÁT NHẠC", "#22C55E")
        except Exception:
            pass

    def switch_session(self, key):
        self._stop_active_music()
        self.current_session = key
        self.current_track_idx = 0
        self.music_volume = SESSIONS[key]["default_volume"]
        self._select_volume_section("music")
        self._refresh_volume_ui()
        self.update_session_ui()
        self._set_music_control_text(
            f"Đã chọn: {SESSIONS[key]['name']}\nBấm ▶ PHÁT NHẠC để phát"
        )
        self.set_status(f"Đã chuyển: {SESSIONS[key]['name']} - Bấm PHÁT để phát", "#3B82F6")

    def update_session_ui(self):
        self.current_track_idx = self.music_playlist_view.update(
            self.current_session,
            self.local_files,
            self.local_durations,
            self.current_track_idx,
        )

    def get_track_title(self, session_key, track_index):
        return self.music_playlist_view.get_track_title(
            session_key,
            track_index,
            self.local_files,
        )

    @classmethod
    def _format_now_playing_title(cls, title):
        if len(title) <= cls.NOW_PLAYING_TITLE_LIMIT:
            return title
        return title[: cls.NOW_PLAYING_TITLE_LIMIT - 3].rstrip() + "..."

    def _move_track_selection(self, offset):
        next_track_index = self.music_playlist_view.move_selection(
            self.current_track_idx,
            offset,
        )
        if next_track_index is not None:
            self.current_track_idx = next_track_index
        return next_track_index

    def on_track_select(self, event):
        if self.music_playlist_view.is_updating:
            return
        self._select_volume_section("music")
        selected_index = self.music_playlist_view.selected_track_index()
        if selected_index is None or selected_index == self.current_track_idx:
            return
        self._stop_active_music()
        self.current_track_idx = selected_index
        try:
            title = self.get_track_title(
                self.current_session,
                self.current_track_idx,
            )
            self._set_music_control_text(
                f"Đã chọn: {title}\nBấm ▶ PHÁT NHẠC để phát"
            )
        except Exception:
            pass

    def change_volume(self, delta):
        self.volume_service.change_active_volume(delta)
        self._refresh_volume_ui()

    def set_volume(self, vol):
        if getattr(self, "_updating_volume_ui", False):
            return
        self.volume_service.set_active_volume(vol)
        self._refresh_volume_ui()

    def mute_toggle(self):
        self.volume_service.toggle_active_mute()
        self._refresh_volume_ui()

    def get_current_filepath(self):
        files = self.local_files.get(self.current_session, [])
        if self.current_track_idx < len(files):
            return files[self.current_track_idx]
        return None

    def _on_playback_stopped_early(self, mode, elapsed, stop_error):
        self._set_music_button("▶ PHÁT NHẠC", "#22C55E")
        self._set_music_control_text(
            "Nhạc bị dừng sớm. Không tự chuyển bài."
        )
        details = f"Backend âm thanh báo trạng thái '{mode}' sau {elapsed:.1f} giây."
        self.set_status("Nhạc bị dừng sớm - không tự chuyển bài", "#EF4444")
        if stop_error:
            details += f"\nKhông thể đóng thiết bị âm thanh: {stop_error}"
        messagebox.showerror("Lỗi phát nhạc", details)

    def _on_playback_error(self, error):
        self.set_status(f"Không thể kiểm tra trạng thái nhạc: {error}", "#EF4444")

    def _on_track_finished(self):
        self._set_music_button("▶ PHÁT NHẠC", "#22C55E")
        if self._move_track_selection(1) is None:
            self._set_music_control_text(
                "Không còn bài đã tải trong session này."
            )
            self.set_status("Danh sách không có bài đã tải", "#F59E0B")
            return
        next_title = self._format_now_playing_title(
            self.get_track_title(self.current_session, self.current_track_idx)
        )
        if self.playlist_replay_enabled:
            self._set_music_control_text(f"Đang chuyển sang: {next_title}")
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
                self._set_music_control_text(
                    "Bài tiếp theo không còn tồn tại."
                )
                self.set_status("Không tìm thấy bài tiếp theo", "#EF4444")
            return
        self._set_music_control_text(
            f"Đã hết bài. Tiếp theo: {next_title}\n"
            "Bấm ▶ PHÁT NHẠC để phát"
        )
        self.set_status("Đã hết bài - Bấm PHÁT để phát bài tiếp", "#F59E0B")

    def play_current(self):
        self._select_volume_section("music")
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
            self._set_music_button("⏸ TẠM DỪNG NHẠC", "#F59E0B")
            self._set_music_control_text(
                f"▶ Nhạc: {track_title}\n{info['name']}"
            )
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
        if self.playback_controller.is_paused:
            try:
                self.playback_controller.resume()
            except Exception as error:
                messagebox.showerror("Lỗi tiếp tục phát", str(error))
                return
            self._set_music_button("⏸ TẠM DỪNG NHẠC", "#F59E0B")
            self._set_music_control_text(self._current_music_control_text())
        elif self.playback_controller.is_playing:
            self.pause_music()
        else:
            self.play_current()

    def pause_music(self):
        self._select_volume_section("music")
        if self.audio_service.available and self.playback_controller.is_playing:
            try:
                self.playback_controller.pause()
            except Exception as error:
                messagebox.showerror("Lỗi tạm dừng", str(error))
                return
            self._set_music_button("▶ TIẾP TỤC NHẠC", "#22C55E")
            self._set_music_control_text(
                self._current_music_control_text(paused=True)
            )
            self.set_status("Tạm dừng nhạc", "#F59E0B")

    def stop_music(self):
        self._select_volume_section("music")
        self.media_playback_controller.cancel_music_resume()
        if self.audio_service.available:
            try:
                self.playback_controller.stop()
            except Exception:
                pass
        self._set_music_button("▶ PHÁT NHẠC", "#22C55E")
        self._set_music_control_text("Đã dừng nhạc")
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
        self._set_music_control_text(
            f"Đã chọn: {title}\nBấm ▶ PHÁT NHẠC để phát"
        )

    def download_current_session(self):
        self.download_controller.download_session(self.current_session)

    def replace_selected_track(self):
        if self.current_track_idx not in self.music_playlist_view.visible_track_indices:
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

    def _on_download_library_updated(self):
        self.scan_local_files()
        self.update_session_ui()
        self._sync_media_fingerprints()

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

    def _apply_video_selection(self, index):
        self._select_volume_section("video")
        path = self.video_playlist[index]
        if path == self.current_video_path:
            self._refresh_video_replay_button()
            return True

        was_restarting = self.video_state == "restarting"
        if was_restarting:
            self._invalidate_video_replay()
            self._active_video_path = None
            self.video_state = "selected"
        elif not self._is_video_active():
            self._invalidate_video_replay()

        self.current_video_index = index
        self.current_video_path = path
        if not self._is_video_active():
            self.video_state = "selected"
        self.refresh_video_playlist_ui()
        self._select_volume_section("video")
        if self._is_video_active():
            self._present_video_state()
        if was_restarting:
            self._resume_music_paused_for_video()
        elif self._active_video_path and self._active_video_path != path:
            self.set_status(
                f"Đang chiếu {os.path.basename(self._active_video_path)}; "
                f"đã chọn {os.path.basename(path)}. Bấm Phát để chuyển.",
                "#3B82F6",
            )
        return True

    def on_video_select(self, event):
        if getattr(self, "_updating_video_list", False):
            return
        selection = self.video_listbox.curselection()
        if (
            not selection
            or selection[0] >= len(self.video_playlist)
            or selection[0] == self.current_video_index
        ):
            return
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
        if (
            self._is_video_active()
            and self.current_video_path != self._active_video_path
        ):
            if self.current_video_path:
                self.play_video(self.current_video_path)
            return
        if self.video_state == "playing":
            try:
                self.media_playback_controller.pause_video()
            except Exception as error:
                messagebox.showerror("Không thể tạm dừng video", str(error))
                return
            self.video_state = "paused"
            self._present_video_state()
            self.set_status("Video đang tạm dừng", "#F59E0B")
            return
        if self.video_state == "paused":
            try:
                self.media_playback_controller.resume_video()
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
        self.media_playback_controller.stop_video(resume_music=False)
        self._active_video_path = path
        self.current_video_path = path
        if path in self.video_playlist:
            self.current_video_index = self.video_playlist.index(path)
            self.refresh_video_playlist_ui()
        self.video_state = "restarting" if replay else "starting"
        self._present_video_state()
        try:
            if self.media_playback_controller.pause_music_for_video():
                self._set_music_button("▶ TIẾP TỤC NHẠC", "#22C55E")
                self._set_music_control_text(
                    self._current_music_control_text(paused=True)
                )
            bounds = get_secondary_display_geometry()
            self.video_preview_host.update_idletasks()
            preview_hwnd = self.video_preview_host.winfo_id()
            self.media_playback_controller.start_video(
                path,
                bounds,
                preview_hwnd,
                repeat=self._is_current_video_replay_enabled(),
                on_finished=lambda: self._on_video_finished(generation, path),
                on_error=lambda error: self._on_native_video_error(
                    error,
                    generation,
                ),
                on_preview_error=lambda error: messagebox.showerror(
                    "Không thể hiển thị preview video",
                    str(error),
                ),
                on_window_close=lambda: self._on_video_window_close(
                    generation,
                ),
            )
        except Exception as failure:
            self._invalidate_video_replay()
            self.media_playback_controller.stop_video(resume_music=False)
            self._active_video_path = None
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
            self.set_status(
                "Không có màn hình phụ; video đang phát trong preview của app",
                "#3B82F6",
            )
        else:
            self.set_status(
                "Video đang phát trên màn hình phụ; preview hiển thị trong app",
                "#3B82F6",
            )

    def _on_native_video_error(self, error, generation=None):
        if generation is not None and generation != self._video_generation:
            return
        self._invalidate_video_replay()
        self.media_playback_controller.stop_video(resume_music=False)
        self._active_video_path = None
        self._finish_video_terminal_state(
            "error",
            str(error),
            select_music_section=True,
        )
        self.set_status("Video gặp lỗi", "#EF4444")
        messagebox.showwarning("Không mở được projector native", str(error))

    def _on_video_window_close(self, generation):
        if generation != self._video_generation:
            return
        self.stop_video()

    def _on_video_finished(self, generation=None, path=None):
        generation = self._video_generation if generation is None else generation
        path = (
            self._active_video_path or self.current_video_path
            if path is None
            else path
        )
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
        self.media_playback_controller.stop_video(resume_music=False)
        if self._should_replay_video(generation, path):
            self.video_state = "restarting"
            self._present_video_state()
            self.set_status("Đang phát lại video...", "#8B5CF6")
            self._video_replay_callback = self.root.after(
                0,
                lambda: self._restart_video(generation, path),
            )
            return
        self._active_video_path = None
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
        self.media_playback_controller.stop_video(resume_music=False)
        self._active_video_path = None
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
        self._select_volume_section("music")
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
        scan_controller = getattr(
            self,
            "music_library_scan_controller",
            None,
        )
        if scan_controller is not None:
            try:
                scan_controller.close()
            except tk.TclError:
                pass
        watcher = getattr(self, "_media_watcher", None)
        if watcher is not None:
            watcher.close()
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

