"""Streaming audio playback through the shared libVLC runtime."""

import os
import time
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

    STARTUP_CHECK_SECONDS = 0.25
    STARTUP_POLL_SECONDS = 0.025

    def __init__(self, runtime: Optional[VlcRuntime] = None):
        self.volume = 0.5
        self._runtime = runtime or shared_vlc_runtime()
        self._player = None
        self._media = None
        self._closed = False
        self._initialization_error: Optional[Exception] = None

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
        self._ensure_player()
        self._release_player(release_media=True)
        try:
            self._player = self._create_player()
            self._media = self._runtime.create_media(absolute_path)
            self._player.set_media(self._media)
        except Exception as error:
            self._release_player(release_media=True)
            raise RuntimeError(
                f"Không thể mở file âm thanh '{absolute_path}': {error}"
            ) from error

    def play(self) -> None:
        self._require_available()
        if self._media is None:
            raise RuntimeError("Chưa tải file âm thanh")
        first_error = self._start_player()
        if first_error is None:
            return
        try:
            self._recreate_player()
        except Exception as error:
            raise RuntimeError(
                f"libVLC audio recovery failed after {first_error}: {error}"
            ) from error
        retry_error = self._start_player()
        if retry_error is not None:
            raise RuntimeError(
                "libVLC không thể phát âm thanh sau một lần tạo lại player; "
                f"first={first_error}; retry={retry_error}"
            )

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
            self._set_volume_checked(self._player)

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

    def _recreate_player(self) -> None:
        media = self._media
        old_player = self._player
        self._player = None
        self._dispose_player(old_player)
        player = self._create_player()
        try:
            player.set_media(media)
        except Exception:
            player.release()
            raise
        self._player = player

    def _start_player(self) -> Optional[str]:
        player = self._player
        try:
            play_result = player.play()
            if play_result == -1:
                return self._audio_detail("play returned -1")
            device_result = player.audio_output_device_set(None, None)
            if device_result not in (None, 0):
                return self._audio_detail(
                    f"audio_output_device_set(default) returned {device_result!r}"
                )
            self._set_unmuted_checked(player)
            self._set_volume_checked(player)
        except Exception as error:
            return self._audio_detail(f"exception={error}")
        states = self._runtime.vlc.State
        deadline = time.monotonic() + self.STARTUP_CHECK_SECONDS
        state = player.get_state()
        while state in (
            states.NothingSpecial,
            states.Opening,
            states.Buffering,
        ) and time.monotonic() < deadline:
            time.sleep(self.STARTUP_POLL_SECONDS)
            state = player.get_state()
        if state in (states.Error, states.Ended, states.Stopped):
            return self._audio_detail(f"state={state}")
        return None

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

    def _set_volume_checked(self, player) -> None:
        requested = round(self.volume * 100)
        result = player.audio_set_volume(requested)
        if result != 0:
            raise RuntimeError(
                f"audio_set_volume({requested}) returned {result!r}"
            )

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
        if media is not None:
            media.release()

