import ctypes
import os
from ctypes import wintypes
from typing import Protocol


class AudioPlayer(Protocol):
    @property
    def available(self) -> bool: ...

    def load(self, path: str) -> None: ...

    def play(self) -> None: ...

    def pause(self) -> None: ...

    def unpause(self) -> None: ...

    def stop(self) -> None: ...

    def set_volume(self, value: float) -> None: ...

    def get_mode(self): ...


class MciAudioService:
    def __init__(self, alias="yepmusic"):
        self.volume = 0.5
        self._alias = alias
        self._open = False
        try:
            self._winmm = ctypes.windll.winmm
            self._mci_send = self._winmm.mciSendStringW
            self._mci_send.argtypes = [
                wintypes.LPCWSTR,
                wintypes.LPWSTR,
                wintypes.UINT,
                wintypes.HWND,
            ]
            self._mci_send.restype = wintypes.UINT
            self._mci_get_error = self._winmm.mciGetErrorStringW
            self._mci_get_error.argtypes = [wintypes.UINT, wintypes.LPWSTR, wintypes.UINT]
            self._mci_get_error.restype = wintypes.BOOL
            self.backend = "mci"
        except Exception:
            self.backend = "none"

    @property
    def available(self) -> bool:
        return self.backend != "none"

    def _send(self, command: str) -> str:
        buffer = ctypes.create_unicode_buffer(256)
        error_code = self._mci_send(command, buffer, len(buffer), None)
        if error_code:
            error = ctypes.create_unicode_buffer(256)
            self._mci_get_error(error_code, error, len(error))
            # In ra terminal để debug
            print(f"[MCI ERROR {error_code}] {error.value} | CMD: {command}")
            raise RuntimeError(error.value or f"MCI error {error_code}: {command}")
        return buffer.value

    def load(self, path: str) -> None:
        if not self.available:
            raise RuntimeError("Windows MCI audio is unavailable")
        if not os.path.isfile(path):
            raise FileNotFoundError(path)
        if self._open:
            self.stop()
        self._send(f'open "{os.path.abspath(path)}" type mpegvideo alias {self._alias}')
        self._open = True
        self.set_volume(self.volume)

    def play(self) -> None:
        if self.backend == "mci":
            self._send(f"play {self._alias}")

    def pause(self) -> None:
        if self.backend == "mci":
            self._send(f"pause {self._alias}")

    def unpause(self) -> None:
        if self.backend == "mci":
            self._send(f"resume {self._alias}")

    def stop(self) -> None:
        if self.backend == "mci" and self._open:
            try:
                self._send(f"stop {self._alias}")
            finally:
                try:
                    self._send(f"close {self._alias}")
                finally:
                    self._open = False

    def set_volume(self, value: float) -> None:
        self.volume = max(0.0, min(1.0, float(value)))
        if self.backend == "mci" and self._open:
            self._send(f"setaudio {self._alias} volume to {int(self.volume * 1000)}")

    def get_mode(self):
        if not self.available or not self._open:
            return None
        return self._send(f"status {self._alias} mode").strip().lower()

