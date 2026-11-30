import ctypes
import os
from ctypes import wintypes
from typing import Optional, Tuple


def enable_per_monitor_dpi_awareness() -> None:
    """Use physical pixels consistently across monitors with different scaling."""
    if os.name != "nt":
        return

    user32 = ctypes.windll.user32
    try:
        # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2
        user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        return
    except (AttributeError, OSError):
        pass

    try:
        # Fallback for older Windows versions.
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except (AttributeError, OSError):
        try:
            user32.SetProcessDPIAware()
        except (AttributeError, OSError):
            pass


def get_secondary_display_geometry() -> Optional[Tuple[int, int, int, int]]:
    if os.name != "nt":
        return None

    class Rect(ctypes.Structure):
        _fields_ = [
            ("left", wintypes.LONG),
            ("top", wintypes.LONG),
            ("right", wintypes.LONG),
            ("bottom", wintypes.LONG),
        ]

    class MonitorInfo(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("rcMonitor", Rect),
            ("rcWork", Rect),
            ("dwFlags", wintypes.DWORD),
        ]

    user32 = ctypes.windll.user32
    callback_type = ctypes.WINFUNCTYPE(
        wintypes.BOOL,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.POINTER(Rect),
        wintypes.LPARAM,
    )
    extended_display = None

    def collect_monitor(handle, device_context, rect, data):
        nonlocal extended_display
        info = MonitorInfo()
        info.cbSize = ctypes.sizeof(info)
        if (
            user32.GetMonitorInfoW(handle, ctypes.byref(info))
            and not info.dwFlags & 1
            and extended_display is None
        ):
            bounds = info.rcMonitor
            extended_display = (
                bounds.left,
                bounds.top,
                bounds.right - bounds.left,
                bounds.bottom - bounds.top,
            )
        return True

    callback = callback_type(collect_monitor)
    user32.GetMonitorInfoW.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(MonitorInfo),
    ]
    user32.GetMonitorInfoW.restype = wintypes.BOOL
    user32.EnumDisplayMonitors.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(Rect),
        callback_type,
        wintypes.LPARAM,
    ]
    user32.EnumDisplayMonitors.restype = wintypes.BOOL
    if not user32.EnumDisplayMonitors(None, None, callback, 0):
        return None
    return extended_display


def place_window_on_display(window, bounds: Tuple[int, int, int, int]) -> None:
    """Cover one display using its physical desktop bounds."""
    x, y, width, height = bounds
    window.update_idletasks()
    user32 = ctypes.windll.user32

    user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.GetAncestor.restype = wintypes.HWND
    user32.SetWindowPos.argtypes = [
        wintypes.HWND,
        wintypes.HWND,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        wintypes.UINT,
    ]
    user32.SetWindowPos.restype = wintypes.BOOL

    native_window = user32.GetAncestor(
        wintypes.HWND(window.winfo_id()),
        2,
    )
    if not native_window:
        raise ctypes.WinError()

    if not user32.SetWindowPos(
        native_window,
        wintypes.HWND(-1),
        x,
        y,
        width,
        height,
        0x0040,
    ):
        raise ctypes.WinError()
