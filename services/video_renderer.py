"""Native libVLC projector rendering directly into a Windows HWND."""

from __future__ import annotations

import os
import tkinter as tk
from dataclasses import dataclass
from typing import Callable, Optional, Protocol, Tuple

from services.display_service import place_window_on_display
from services.vlc_runtime import VlcRuntime, shared_vlc_runtime

DisplayBounds = Tuple[int, int, int, int]


@dataclass(frozen=True)
class NativeRendererStats:
    decoded_frames: int = 0
    presented_frames: int = 0
    dropped_frames: int = 0


class ProjectorRenderer(Protocol):
    @property
    def available(self) -> bool: ...
    @property
    def is_playing(self) -> bool: ...
    @property
    def is_paused(self) -> bool: ...
    @property
    def stats(self) -> NativeRendererStats: ...
    def start(self, path: str, bounds: DisplayBounds, on_finished: Optional[Callable[[], None]] = None, on_error: Optional[Callable[[Exception], None]] = None) -> None: ...
    def pause(self) -> None: ...
    def resume(self) -> None: ...
    def stop(self) -> None: ...
    def set_volume(self, value: float) -> None: ...
    def close(self) -> None: ...


class VlcProjectorRenderer:
    """Let libVLC decode, synchronize audio, and render into a native host."""

    def __init__(self, root, runtime: Optional[VlcRuntime] = None):
        self._root = root
        self._runtime = runtime or shared_vlc_runtime()
        self._player = None
        self._media = None
        self._window = None
        self._event_manager = None
        self._callbacks = []
        self._playing = False
        self._paused = False
        self._volume = 0.5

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
    def stats(self) -> NativeRendererStats:
        return NativeRendererStats()

    def start(self, path, bounds, on_finished=None, on_error=None) -> None:
        self.stop()
        if not self.available:
            detail = self._runtime.error
            raise RuntimeError(f"Projector libVLC không khả dụng: {detail or 'thiếu runtime/DLL/plugins'}")
        if not path or not os.path.isfile(path):
            raise FileNotFoundError(path)
        if bounds[2] <= 0 or bounds[3] <= 0:
            raise ValueError("Monitor bounds are invalid")

        window = tk.Toplevel(self._root)
        window.withdraw()
        window.configure(bg="black")
        window.overrideredirect(True)
        window.attributes("-topmost", True)
        window.update_idletasks()
        place_window_on_display(window, bounds)
        window.deiconify()
        window.update_idletasks()

        player = self._runtime.create_player()
        media = self._runtime.create_media(path)
        player.set_media(media)
        player.set_hwnd(window.winfo_id())
        player.video_set_scale(0)
        player.audio_set_volume(round(self._volume * 100))

        self._window = window
        self._player = player
        self._media = media
        self._attach_events(on_finished, on_error)
        if player.play() == -1:
            self.stop()
            raise RuntimeError("libVLC không thể bắt đầu phát video")
        self._playing = True
        self._paused = False

    def _attach_events(self, on_finished, on_error) -> None:
        vlc = self._runtime.vlc
        manager = self._player.event_manager()

        def finish(_event):
            if on_finished:
                self._root.after(0, on_finished)

        def fail(_event):
            if on_error:
                self._root.after(0, lambda: on_error(RuntimeError("libVLC gặp lỗi khi phát video")))

        manager.event_attach(vlc.EventType.MediaPlayerEndReached, finish)
        manager.event_attach(vlc.EventType.MediaPlayerEncounteredError, fail)
        self._event_manager = manager
        self._callbacks = [finish, fail]

    def pause(self) -> None:
        if self._player is not None and self._playing and not self._paused:
            self._player.set_pause(1)
            self._paused = True

    def resume(self) -> None:
        if self._player is not None and self._playing and self._paused:
            self._player.set_pause(0)
            self._paused = False

    def set_volume(self, value: float) -> None:
        self._volume = max(0.0, min(1.0, float(value)))
        if self._player is not None:
            self._player.audio_set_volume(round(self._volume * 100))

    def stop(self) -> None:
        player, media, window = self._player, self._media, self._window
        self._player = self._media = self._window = self._event_manager = None
        self._callbacks = []
        self._playing = self._paused = False
        if player is not None:
            player.stop()
            player.set_media(None)
            player.release()
        if media is not None:
            media.release()
        if window is not None:
            try:
                window.destroy()
            except tk.TclError:
                pass

    def close(self) -> None:
        self.stop()
