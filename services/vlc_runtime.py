"""Shared, production-safe libVLC runtime discovery and initialization."""

from __future__ import annotations

import os
import sys
import threading
from pathlib import Path
from typing import Optional

VLC_VERSION = "3.0.21"
VLC_RUNTIME_ENV = "YEP_VLC_RUNTIME"


class VlcRuntimeError(RuntimeError):
    """Raised when the packaged libVLC runtime cannot be loaded."""


def application_root() -> Path:
    bundle_root = getattr(sys, "_MEIPASS", None)
    if bundle_root:
        return Path(bundle_root).resolve()
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[1]


def find_vlc_runtime(explicit_path: Optional[str] = None) -> Optional[Path]:
    candidates = []
    if explicit_path:
        candidates.append(Path(explicit_path))
    environment_path = os.environ.get(VLC_RUNTIME_ENV)
    if environment_path:
        candidates.append(Path(environment_path))

    root = application_root()
    candidates.extend(
        (
            root / "vlc",
            root / "vendor" / "vlc" / f"vlc-{VLC_VERSION}",
        )
    )
    if getattr(sys, "frozen", False):
        candidates.append(Path(sys.executable).resolve().parent / "vlc")

    for candidate in candidates:
        resolved = candidate.expanduser().resolve()
        if (
            (resolved / "libvlc.dll").is_file()
            and (resolved / "libvlccore.dll").is_file()
            and (resolved / "plugins").is_dir()
        ):
            return resolved
    return None


class VlcRuntime:
    """Own exactly one libVLC Instance and its Windows DLL search handle."""

    def __init__(self, runtime_path: Optional[str] = None, vlc_module=None):
        self.runtime_path = find_vlc_runtime(runtime_path)
        self._vlc = vlc_module
        self._instance = None
        self._dll_directory = None
        self._lock = threading.RLock()
        self._initialization_error: Optional[Exception] = None

    @property
    def available(self) -> bool:
        try:
            self.get_instance()
            return True
        except VlcRuntimeError:
            return False

    @property
    def error(self) -> Optional[Exception]:
        return self._initialization_error

    def get_instance(self):
        with self._lock:
            if self._instance is not None:
                return self._instance
            if self._initialization_error is not None:
                raise VlcRuntimeError(str(self._initialization_error))
            try:
                self._initialize()
            except Exception as error:
                self._initialization_error = error
                raise VlcRuntimeError(str(error)) from error
            return self._instance

    def _initialize(self) -> None:
        if self.runtime_path is None and self._vlc is None:
            raise VlcRuntimeError(
                "Không tìm thấy runtime VLC đóng gói. Cần có thư mục 'vlc' chứa "
                "libvlc.dll, libvlccore.dll và plugins."
            )

        if self.runtime_path is not None:
            runtime = str(self.runtime_path)
            os.environ["PYTHON_VLC_LIB_PATH"] = str(self.runtime_path / "libvlc.dll")
            os.environ["PYTHON_VLC_MODULE_PATH"] = runtime
            os.environ["VLC_PLUGIN_PATH"] = str(self.runtime_path / "plugins")
            if os.name == "nt" and hasattr(os, "add_dll_directory"):
                self._dll_directory = os.add_dll_directory(runtime)

        if self._vlc is None:
            try:
                import vlc
            except Exception as error:
                raise VlcRuntimeError(
                    f"Không thể nạp python-vlc hoặc libVLC: {error}"
                ) from error
            self._vlc = vlc

        try:
            self._instance = self._vlc.Instance(
                "--no-video-title-show",
                "--avcodec-hw=any",
                "--aout=mmdevice",
                "--quiet",
            )
        except Exception as error:
            raise VlcRuntimeError(f"Không thể khởi tạo libVLC: {error}") from error
        if self._instance is None:
            raise VlcRuntimeError("libVLC không trả về runtime instance hợp lệ")

    @property
    def vlc(self):
        self.get_instance()
        return self._vlc

    def create_player(self):
        player = self.get_instance().media_player_new()
        if player is None:
            raise VlcRuntimeError("libVLC không tạo được MediaPlayer")
        return player

    def create_media(self, path: str):
        return self.get_instance().media_new_path(os.path.abspath(path))

    def close(self) -> None:
        with self._lock:
            instance = self._instance
            self._instance = None
            if instance is not None:
                instance.release()
            if self._dll_directory is not None:
                self._dll_directory.close()
                self._dll_directory = None


_SHARED_RUNTIME = VlcRuntime()


def shared_vlc_runtime() -> VlcRuntime:
    return _SHARED_RUNTIME
