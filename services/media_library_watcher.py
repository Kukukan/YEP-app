"""Lightweight Tk polling lifecycle for external media changes."""

from typing import Callable, Optional


class MediaLibraryWatcher:
    def __init__(
        self,
        schedule: Callable,
        cancel: Callable,
        poll: Callable[[], None],
        interval_ms: int = 1500,
    ):
        self._schedule = schedule
        self._cancel = cancel
        self._poll = poll
        self.interval_ms = interval_ms
        self._callback: Optional[object] = None
        self._closed = False

    @property
    def pending(self) -> bool:
        return self._callback is not None

    def start(self) -> None:
        if self._closed or self._callback is not None:
            return
        self._callback = self._schedule(self.interval_ms, self._run)

    def _run(self) -> None:
        self._callback = None
        if self._closed:
            return
        try:
            self._poll()
        finally:
            self.start()

    def close(self) -> None:
        self._closed = True
        if self._callback is None:
            return
        callback = self._callback
        self._callback = None
        try:
            self._cancel(callback)
        except Exception:
            pass