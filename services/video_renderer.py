"""Render libVLC video into a Windows display or an in-app preview."""

from __future__ import annotations

import os
import tkinter as tk
from typing import Callable, Optional, Protocol, Tuple

from services.display_service import place_window_on_display
from services.vlc_runtime import VlcRuntime, shared_vlc_runtime

DisplayBounds = Tuple[int, int, int, int]


class ProjectorRenderer(Protocol):
    @property
    def available(self) -> bool: ...
    @property
    def is_playing(self) -> bool: ...
    @property
    def is_paused(self) -> bool: ...
    @property
    def is_native_repeat_active(self) -> bool: ...
    def start(self, path: str, bounds: Optional[DisplayBounds], preview_hwnd: int, repeat: bool = False, on_finished: Optional[Callable[[], None]] = None, on_error: Optional[Callable[[Exception], None]] = None, on_preview_error: Optional[Callable[[Exception], None]] = None, on_window_close: Optional[Callable[[], None]] = None) -> None: ...
    def pause(self) -> None: ...
    def resume(self) -> None: ...
    def stop(self) -> None: ...
    def set_volume(self, value: float) -> None: ...
    def close(self) -> None: ...


class VlcProjectorRenderer:
    """Render video to a second display and keep an in-app preview."""

    LOCAL_FILE_CACHE_MS = 300
    PREVIEW_SYNC_INTERVAL_MS = 750
    PREVIEW_DRIFT_THRESHOLD_MS = 350

    def __init__(self, root, runtime: Optional[VlcRuntime] = None):
        self._root = root
        self._runtime = runtime or shared_vlc_runtime()
        self._player = None
        self._media = None
        self._preview_player = None
        self._preview_media = None
        self._window = None
        self._event_manager = None
        self._callbacks = []
        self._playing = False
        self._paused = False
        self._volume = 0.5
        self._path = None
        self._preview_hwnd = None
        self._sync_callback = None
        self._generation = 0
        self._native_repeat_active = False

    @property
    def available(self) -> bool:
        return os.name == "nt" and self._runtime.available

    @property
    def is_playing(self) -> bool:
        return self._playing and not self._paused

    @property
    def is_paused(self) -> bool:
        return self._playing and self._paused

    @property
    def is_native_repeat_active(self) -> bool:
        return self._playing and self._native_repeat_active

    def start(
        self,
        path,
        bounds: Optional[DisplayBounds],
        preview_hwnd,
        repeat=False,
        on_finished=None,
        on_error=None,
        on_preview_error=None,
        on_window_close=None,
    ) -> None:
        self.stop()
        if not self.available:
            detail = self._runtime.error
            raise RuntimeError(f"Video libVLC không khả dụng: {detail or 'thiếu runtime/DLL/plugins'}")
        if not path or not os.path.isfile(path):
            raise FileNotFoundError(path)
        if not preview_hwnd:
            raise ValueError("Thiếu vùng preview trong ứng dụng")
        if bounds is not None and (bounds[2] <= 0 or bounds[3] <= 0):
            raise ValueError("Monitor bounds are invalid")

        self._native_repeat_active = bool(repeat)
        self._path = path
        self._preview_hwnd = preview_hwnd
        generation = self._generation
        output_hwnd = preview_hwnd
        if bounds is not None:
            window = tk.Toplevel(self._root)
            self._window = window
            window.configure(bg="black")
            window.overrideredirect(True)
            window.protocol(
                "WM_DELETE_WINDOW",
                on_window_close or self.stop,
            )
            window.geometry(
                f"{bounds[2]}x{bounds[3]}"
                f"{bounds[0]:+d}{bounds[1]:+d}"
            )
            window.deiconify()
            window.update_idletasks()
            place_window_on_display(window, bounds)
            output_hwnd = window.winfo_id()

        self._start_projector(
            path,
            output_hwnd,
            generation,
            repeat,
            on_finished,
            on_error,
        )
        if bounds is not None:
            self._start_preview(
                path,
                preview_hwnd,
                generation,
                repeat,
                on_preview_error,
            )

    def _start_projector(
        self,
        path,
        hwnd,
        generation,
        repeat,
        on_finished,
        on_error,
    ) -> None:
        first_error = self._try_start_projector(
            path,
            hwnd,
            generation,
            repeat,
            on_finished,
            on_error,
        )
        if first_error is None:
            return

        self._release_projector()
        retry_error = self._try_start_projector(
            path,
            hwnd,
            generation,
            repeat,
            on_finished,
            on_error,
        )
        if retry_error is not None:
            self.stop()
            raise RuntimeError(
                "libVLC không thể khởi tạo audio video sau một lần tạo lại "
                f"projector; first={first_error}; retry={retry_error}"
            )

    def _try_start_projector(
        self,
        path,
        hwnd,
        generation,
        repeat,
        on_finished,
        on_error,
    ) -> Optional[str]:
        try:
            player, media = self._create_player(path, hwnd, repeat=repeat)
            self._player = player
            self._media = media
            self._attach_events(generation, on_finished, on_error)
            self._prepare_projector_audio(player)
            play_result = player.play()
            if play_result == -1:
                return "play returned -1"
            self._select_projector_audio_track(player)
            startup_error = self._verify_projector_startup(player)
            if startup_error is not None:
                return startup_error
            self._playing = True
            self._paused = False
            return None
        except Exception as error:
            return str(error)

    def _start_preview(
        self,
        path,
        hwnd,
        generation,
        repeat,
        on_preview_error,
    ) -> bool:
        try:
            player, media = self._create_player(
                path,
                hwnd,
                no_audio=True,
                repeat=repeat,
            )
            current_time = self._player.get_time() if self._player is not None else -1
            if player.play() == -1:
                raise RuntimeError("libVLC không thể bắt đầu preview")
            if current_time >= 0:
                player.set_time(current_time)
            if self._paused:
                player.set_pause(1)
            self._preview_player = player
            self._preview_media = media
            self._schedule_preview_sync(generation)
            return True
        except Exception as error:
            if 'player' in locals():
                self._release_player(player, media)
            self._preview_player = self._preview_media = None
            if on_preview_error:
                self._root.after(0, lambda failure=error: on_preview_error(failure))
            return False

    def _prepare_projector_audio(self, player) -> None:
        """Use the current shared Windows output and ensure projector audio is audible."""
        set_device = getattr(player, "audio_output_device_set", None)
        if set_device is not None:
            device_result = set_device(None, None)
            if device_result not in (None, 0):
                raise RuntimeError(
                    "audio_output_device_set(default) returned "
                    f"{device_result!r}"
                )

        mute_result = player.audio_set_mute(False)
        if mute_result not in (None, 0):
            raise RuntimeError(
                f"libVLC không thể bật tiếng video: audio_set_mute(False) "
                f"returned {mute_result!r}"
            )

        get_mute = getattr(player, "audio_get_mute", None)
        if get_mute is not None:
            mute_state = get_mute()
            # libVLC returns -1 while MMDevice has not exposed mute state yet.
            # Only an explicit positive value means the player is still muted.
            if isinstance(mute_state, (int, bool)) and mute_state > 0:
                raise RuntimeError("libVLC vẫn đang tắt tiếng video")

        self._set_projector_volume(player)

    def _set_projector_volume(self, player) -> None:
        volume = round(self._volume * 100)
        volume_result = player.audio_set_volume(volume)
        if volume_result not in (None, 0):
            raise RuntimeError(
                f"libVLC không thể đặt âm lượng video {volume}%: "
                f"audio_set_volume returned {volume_result!r}"
            )

    def _select_projector_audio_track(self, player) -> None:
        track_count = self._audio_track_count(player)
        current_track = self._audio_track(player)
        if track_count > 1 and current_track < 0:
            descriptions = getattr(player, "audio_get_track_description", lambda: [])()
            valid_tracks = [
                track_id
                for track_id, _description in (descriptions or [])
                if track_id >= 0
            ]
            if valid_tracks:
                result = player.audio_set_track(valid_tracks[0])
                if result not in (None, 0):
                    raise RuntimeError(
                        f"libVLC không thể chọn audio track {valid_tracks[0]}"
                    )

    def _verify_projector_startup(self, player) -> Optional[str]:
        states = self._runtime.vlc.State
        state = player.get_state()
        if state in (states.Error, states.Ended, states.Stopped):
            return f"state={state}"
        return None

    @staticmethod
    def _audio_track_count(player) -> int:
        getter = getattr(player, "audio_get_track_count", None)
        if getter is None:
            return 0
        value = getter()
        return value if isinstance(value, int) else 0

    @staticmethod
    def _audio_track(player) -> int:
        getter = getattr(player, "audio_get_track", None)
        if getter is None:
            return -1
        value = getter()
        return value if isinstance(value, int) else -1

    def _schedule_preview_sync(self, generation) -> None:
        if self._sync_callback is not None or generation != self._generation:
            return
        self._sync_callback = self._root.after(
            self.PREVIEW_SYNC_INTERVAL_MS,
            lambda: self._sync_preview(generation),
        )

    def _sync_preview(self, generation) -> None:
        self._sync_callback = None
        if generation != self._generation:
            return
        if self._player is None or self._preview_player is None:
            return
        try:
            projector_time = self._player.get_time()
            preview_time = self._preview_player.get_time()
            if (
                projector_time >= 0
                and preview_time >= 0
                and abs(projector_time - preview_time)
                > self.PREVIEW_DRIFT_THRESHOLD_MS
            ):
                self._preview_player.set_time(projector_time)
        except Exception:
            pass
        self._schedule_preview_sync(generation)

    def _create_player(self, path, hwnd, no_audio=False, repeat=False):
        player = self._runtime.create_player()
        media = self._runtime.create_media(path)
        try:
            media.add_option(f":file-caching={self.LOCAL_FILE_CACHE_MS}")
            if no_audio:
                media.add_option(":no-audio")
            if repeat:
                # libVLC repeats inside the same input/player. This avoids the
                # visible and audible gap caused by releasing and recreating
                # the projector at MediaPlayerEndReached.
                media.add_option(":input-repeat=65535")
            player.set_media(media)
            player.set_hwnd(hwnd)
            player.video_set_scale(0)
        except Exception:
            self._release_player(player, media)
            raise
        return player, media

    def _attach_events(self, generation, on_finished, on_error) -> None:
        vlc = self._runtime.vlc
        manager = self._player.event_manager()

        def finish(_event):
            if on_finished and generation == self._generation:
                self._root.after(
                    0,
                    lambda: on_finished()
                    if generation == self._generation
                    else None,
                )

        def fail(_event):
            if on_error and generation == self._generation:
                self._root.after(
                    0,
                    lambda: on_error(RuntimeError("libVLC gặp lỗi khi phát video"))
                    if generation == self._generation
                    else None,
                )

        manager.event_attach(vlc.EventType.MediaPlayerEndReached, finish)
        manager.event_attach(vlc.EventType.MediaPlayerEncounteredError, fail)
        self._event_manager = manager
        self._callbacks = [finish, fail]

    def pause(self) -> None:
        if self._player is not None and self._playing and not self._paused:
            self._set_paused(True)
            self._paused = True

    def resume(self) -> None:
        if self._player is not None and self._playing and self._paused:
            self._set_paused(False)
            self._paused = False

    def _set_paused(self, paused: bool) -> None:
        value = int(paused)
        self._player.set_pause(value)
        if self._preview_player is not None:
            self._preview_player.set_pause(value)

    def set_volume(self, value: float) -> None:
        self._volume = max(0.0, min(1.0, float(value)))
        if self._player is not None:
            self._set_projector_volume(self._player)

    def stop(self) -> None:
        self._generation += 1
        self._native_repeat_active = False
        self._cancel_preview_sync()
        window = self._window
        self._window = None
        self._playing = self._paused = False
        self._path = None
        self._preview_hwnd = None
        self._release_preview()
        self._release_projector()
        if window is not None:
            try:
                window.destroy()
            except tk.TclError:
                pass

    def close(self) -> None:
        self.stop()

    def _cancel_preview_sync(self) -> None:
        if self._sync_callback is not None:
            try:
                self._root.after_cancel(self._sync_callback)
            except tk.TclError:
                pass
            self._sync_callback = None

    def _detach_events(self) -> None:
        manager = self._event_manager
        self._event_manager = None
        self._callbacks = []
        if manager is None:
            return
        events = self._runtime.vlc.EventType
        for event_type in (
            events.MediaPlayerEndReached,
            events.MediaPlayerEncounteredError,
        ):
            try:
                manager.event_detach(event_type)
            except Exception:
                pass

    def _release_projector(self) -> None:
        player, media = self._take_player_pair("_player", "_media")
        self._detach_events()
        self._release_player(player, media)

    def _release_preview(self) -> None:
        player, media = self._take_player_pair(
            "_preview_player",
            "_preview_media",
        )
        self._release_player(player, media)

    def _take_player_pair(self, player_attribute, media_attribute):
        player = getattr(self, player_attribute)
        media = getattr(self, media_attribute)
        setattr(self, player_attribute, None)
        setattr(self, media_attribute, None)
        return player, media

    def _release_player(self, player, media) -> None:
        if player is not None:
            try:
                player.stop()
            finally:
                try:
                    player.set_media(None)
                finally:
                    player.release()
        if media is not None:
            media.release()
