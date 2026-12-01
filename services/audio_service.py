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

    def set_volume(self, value: float) -> bool: ...

    def get_mode(self) -> Optional[str]: ...

    def close(self) -> None: ...


class VlcAudioService:
    """AudioPlayer that streams media instead of decoding it fully into RAM."""

    def __init__(self, runtime: Optional[VlcRuntime] = None):
        self.volume = 0.5
        self._runtime = runtime or shared_vlc_runtime()
        self._player = None
        self._media = None
        self._volume_pending = True
        self._closed = False
        self._initialization_error: Optional[Exception] = None
        try:
            self._player = self._create_player()
        except Exception as error:
            self._initialization_error = error

    @property
    def available(self) -> bool:
        return not self._closed and self._initialization_error is None

    def _ensure_player(self) -> None:
        if self._player is not None:
            return
        if self._closed:
            self._require_available()
        try:
            self._player = self._create_player()
        except Exception as error:
            self._initialization_error = error
            self._require_available()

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
        if self._player is None:
            self._ensure_player()
        elif self._media is not None:
            self.stop()
        try:
            if self._player is None:
                self._player = self._create_player()
            self._media = self._runtime.create_media(absolute_path)
            self._media.add_option(":file-caching=0")
            self._player.set_media(self._media)
            self._volume_pending = True
        except Exception as error:
            self._release_player(release_media=True)
            raise RuntimeError(
                f"Không thể mở file âm thanh '{absolute_path}': {error}"
            ) from error

    def play(self) -> None:
        self._require_available()
        if self._media is None:
            raise RuntimeError("Chưa tải file âm thanh")
        self._set_unmuted_checked(self._player)
        if self._player.play() == -1:
            raise RuntimeError(self._audio_detail("play returned -1"))
        self.set_volume(self.volume)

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

    def set_volume(self, value: float) -> bool:
        volume = max(0.0, min(1.0, float(value)))
        if volume != self.volume:
            self._volume_pending = True
        self.volume = volume
        if not self._volume_pending:
            return True
        if self._player is None or self._media is None:
            return False
        states = self._runtime.vlc.State
        if self._player.get_state() not in (states.Playing, states.Paused):
            return False
        if not self._set_volume_checked(self._player):
            return False
        self._volume_pending = False
        return True

    def get_mode(self) -> Optional[str]:
        if not self.available:
            return None
        state = self._player.get_state()
        vlc = self._runtime.vlc
        if self._volume_pending and state in (vlc.State.Playing, vlc.State.Paused):
            self.set_volume(self.volume)
        if state == vlc.State.Paused:
            return "paused"
        if state in (vlc.State.Opening, vlc.State.Buffering, vlc.State.Playing):
            return "playing"
        return "stopped"

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._release_player(release_media=True)

    def _create_player(self):
        player = self._runtime.create_player()
        try:
            result = player.audio_output_device_set(None, None)
            if result not in (None, 0):
                raise RuntimeError(
                    f"audio_output_device_set(default) returned {result!r}"
                )
            return player
        except Exception:
            player.release()
            raise

    def _set_unmuted_checked(self, player) -> None:
        result = player.audio_set_mute(False)
        if result not in (None, 0):
            raise RuntimeError(f"audio_set_mute(False) returned {result!r}")
        getter = getattr(player, "audio_get_mute", None)
        if getter is None:
            return
        mute_state = getter()
        # libVLC returns -1 when mute state is not available yet, which is
        # normal for a newly-created player before media playback starts.
        # Only an explicit positive value means the player is still muted.
        if isinstance(mute_state, (int, bool)) and mute_state > 0:
            raise RuntimeError("audio_set_mute(False) did not unmute the player")

    def _set_volume_checked(self, player) -> bool:
        requested = round(self.volume * 100)
        result = player.audio_set_volume(requested)
        if result == -1:
            return False
        if result != 0:
            raise RuntimeError(
                f"audio_set_volume({requested}) returned {result!r}"
            )
        return True

    def _audio_detail(self, reason: str) -> str:
        try:
            state = self._player.get_state()
        except Exception as error:
            state = f"unavailable ({error})"
        try:
            device = self._player.audio_output_device_get()
        except Exception as error:
            device = f"unavailable ({error})"
        return f"{reason}, state={state}, output=mmdevice, device={device!r}"

    def _release_player(self, release_media: bool) -> None:
        player = self._player
        self._player = None
        self._dispose_player(player)
        if release_media:
            self._release_media()

    @staticmethod
    def _dispose_player(player) -> None:
        if player is None:
            return
        try:
            player.stop()
        finally:
            try:
                player.set_media(None)
            finally:
                player.release()

    def _release_media(self) -> None:
        media = self._media
        self._media = None
        self._volume_pending = True
        if media is not None:
            media.release()

