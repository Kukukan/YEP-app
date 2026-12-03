"""Run music-library scans off the UI thread and publish current results."""

import queue
import threading
from typing import Callable, Dict, List, Optional, Tuple

from domain import Session
from services.music_library import MusicLibraryPort

MusicFiles = Dict[str, List[Optional[str]]]
MusicDurations = Dict[str, List[Optional[float]]]
MusicFingerprint = Tuple[Tuple[str, int, int], ...]


class MusicLibraryScanController:
    POLL_INTERVAL_MS = 10

    def __init__(
        self,
        music_library: MusicLibraryPort,
        sessions: Dict[str, Session],
        schedule: Callable[[int, Callable[[], None]], object],
        cancel: Callable[[object], None],
        on_scan_applied: Callable[
            [MusicFiles, MusicDurations, Optional[MusicFingerprint]],
            None,
        ],
        on_scan_error: Callable[[Exception], None],
        on_scan_complete: Callable[[], None],
        is_closed: Callable[[], bool],
    ):
        self.music_library = music_library
        self.sessions = sessions
        self.schedule = schedule
        self.cancel = cancel
        self.on_scan_applied = on_scan_applied
        self.on_scan_error = on_scan_error
        self.on_scan_complete = on_scan_complete
        self.is_closed = is_closed
        self.generation = 0
        self._running = False
        self._results = queue.Queue()
        self._callback = None

    def start(self) -> None:
        self.generation += 1
        if self._running or self.is_closed():
            return
        self._running = True
        generation = self.generation
        self._schedule_result_check()
        threading.Thread(
            target=self._scan_in_background,
            args=(generation,),
            daemon=True,
        ).start()

    def close(self) -> None:
        self.generation += 1
        callback = self._callback
        self._callback = None
        if callback is not None:
            self.cancel(callback)

    def _schedule_result_check(self) -> None:
        if self.is_closed() or self._callback is not None:
            return
        self._callback = self.schedule(
            self.POLL_INTERVAL_MS,
            self._check_result,
        )

    def _check_result(self) -> None:
        self._callback = None
        if self.is_closed():
            return
        try:
            kind, generation, payload = self._results.get_nowait()
        except queue.Empty:
            if self._running:
                self._schedule_result_check()
            return

        if generation != self.generation:
            self._finish(restart=True)
            return
        if kind == "error":
            self.on_scan_error(payload)
        else:
            files, durations, fingerprint = payload
            self.on_scan_applied(files, durations, fingerprint)
        self._finish()

    def _scan_in_background(self, generation: int) -> None:
        try:
            scan_with_fingerprint = getattr(
                self.music_library,
                "scan_with_fingerprint",
                None,
            )
            if scan_with_fingerprint is None:
                files, durations = self.music_library.scan(self.sessions)
                fingerprint = self.music_library.fingerprint()
            else:
                files, durations, fingerprint = scan_with_fingerprint(
                    self.sessions
                )
            result = ("success", generation, (files, durations, fingerprint))
        except Exception as error:
            result = ("error", generation, error)
        self._results.put(result)

    def _finish(self, restart: bool = False) -> None:
        self._running = False
        if restart:
            if not self.is_closed():
                self.start()
            return
        if not self.is_closed():
            self.on_scan_complete()
