"""Streaming audio playback through the shared libVLC runtime."""

import os
from typing import Optional, Protocol

from services.vlc_runtime import VlcRuntime, shared_vlc_runtime


class AudioPlayer(Protocol):
    @property
    def available(self) -> bool: ...

    def load(self, path: str) -> None: ...

    def play(self) -> None: ...

    def pause(self) -> None: ...

    def unpause(self) -> None: ...

    def stop(self) -> None: ...

    def set_volume(self, value: float) -> None: ...

    def get_mode(self) -> Optional[str]: ...

    def close(self) -> None: ...


class VlcAudioService:
    """AudioPlayer that streams media instead of decoding it fully into RAM."""

    def __init__(self, runtime: Optional[VlcRuntime] = None):
        self.volume = 0.5
        self.backend = "none"
        self._runtime = runtime or shared_vlc_runtime()
        self._player = None
        self._media = None
        self._closed = False
        self._initialization_error: Optional[Exception] = None
        try:
            self._player = self._runtime.create_player()
            self._player.audio_set_volume(50)
            self.backend = "libvlc"
        except Exception as error:
            self._initialization_error = error

    @property
    def available(self) -> bool:
        return self.backend == "libvlc" and not self._closed

    def _require_available(self) -> None:
        if self.available:
            return
        detail = (
            f": {self._initialization_error}"
            if self._initialization_error
            else ""
        )
        raise RuntimeError(f"Thiết bị âm thanh libVLC không khả dụng{detail}")

    def load(self, path: str) -> None:
        self._require_available()
        absolute_path = os.path.abspath(path)
        if not os.path.isfile(absolute_path):
            raise FileNotFoundError(path)
        self.stop()
        try:
            self._media = self._runtime.create_media(absolute_path)
            self._player.set_media(self._media)
        except Exception as error:
            self._release_media()
            raise RuntimeError(
                f"Không thể mở file âm thanh '{absolute_path}': {error}"
            ) from error

    def play(self) -> None:
        self._require_available()
        if self._media is None:
            raise RuntimeError("Chưa tải file âm thanh")
        if self._player.play() == -1:
            raise RuntimeError("libVLC không thể bắt đầu phát âm thanh")

    def pause(self) -> None:
        if self.available and self.get_mode() == "playing":
            self._player.set_pause(1)

    def unpause(self) -> None:
        if self.available and self.get_mode() == "paused":
            self._player.set_pause(0)

    def stop(self) -> None:
        if self._player is not None:
            self._player.stop()
            self._player.set_media(None)
        self._release_media()

    def set_volume(self, value: float) -> None:
        self.volume = max(0.0, min(1.0, float(value)))
        if self._player is not None:
            self._player.audio_set_volume(round(self.volume * 100))

    def get_mode(self) -> Optional[str]:
        if not self.available:
            return None
        state = self._player.get_state()
        vlc = self._runtime.vlc
        if state == vlc.State.Paused:
            return "paused"
        if state in (vlc.State.Opening, vlc.State.Buffering, vlc.State.Playing):
            return "playing"
        return "stopped"

    def close(self) -> None:
        if self._closed:
            return
        self.stop()
        self._closed = True
        if self._player is not None:
            self._player.release()
            self._player = None
        self.backend = "none"

    def _release_media(self) -> None:
        media = self._media
        self._media = None
        if media is not None:
            media.release()

