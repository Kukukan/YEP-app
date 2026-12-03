import time
from typing import Callable, Optional

from domain import (
    PLAYBACK_START_GRACE_SECONDS,
    should_advance_track,
)
from services.audio_service import AudioPlayer


class PlaybackController:
    def __init__(
        self,
        audio: AudioPlayer,
        schedule: Callable[[int, Callable[[], None]], object],
        on_track_finished: Callable[[], None],
        on_early_stop: Callable[[object, float, Optional[str]], None],
        on_error: Callable[[Exception], None],
        volume_provider: Optional[Callable[[], float]] = None,
    ):
        self.audio = audio
        self.schedule = schedule
        self.on_track_finished = on_track_finished
        self.on_early_stop = on_early_stop
        self.on_error = on_error
        self.volume_provider = volume_provider
        self.is_playing = False
        self.is_paused = False
        self.track_started_at = None
        self.track_elapsed_before_pause = 0.0
        self.track_duration = None
        self._volume = 0.5
        self._check_generation = 0

    @property
    def is_active(self) -> bool:
        return self.is_playing or self.is_paused

    def start(self, path: str, volume: float, duration: Optional[float]) -> None:
        self._check_generation += 1
        generation = self._check_generation
        self._volume = volume
        try:
            self.audio.load(path)
            self.audio.set_volume(volume)
            self.audio.play()
        except Exception:
            try:
                self.audio.stop()
            except Exception:
                pass
            self._reset()
            raise

        self.is_playing = True
        self.is_paused = False
        self.track_started_at = time.monotonic()
        self.track_elapsed_before_pause = 0.0
        self.track_duration = duration
        try:
            volume_applied = self.audio.set_volume(volume)
        except Exception as error:
            self.on_error(error)
        else:
            if not volume_applied:
                self._schedule_volume_apply(generation)
        self._schedule_check(generation)

    def pause(self) -> None:
        if not self.is_playing:
            return
        self.audio.pause()
        if self.track_started_at is not None:
            self.track_elapsed_before_pause += time.monotonic() - self.track_started_at
            self.track_started_at = None
        self.is_paused = True

    def resume(self) -> None:
        if not self.is_paused:
            return
        self.audio.unpause()
        self.is_paused = False
        self.is_playing = True
        self.track_started_at = time.monotonic()
        self._schedule_check(self._check_generation)

    def stop(self) -> None:
        self._check_generation += 1
        try:
            self.audio.stop()
        finally:
            self._reset()

    def get_elapsed(self) -> float:
        elapsed = self.track_elapsed_before_pause
        if self.track_started_at is not None:
            elapsed += time.monotonic() - self.track_started_at
        return elapsed

    def check_music_end(self, generation=None) -> None:
        if generation is not None and generation != self._check_generation:
            return
        if not self.is_playing or self.is_paused:
            return

        try:
            mode = self.audio.get_mode()
        except Exception as error:
            self.on_error(error)
            self._schedule_check(self._check_generation)
            return

        elapsed = self.get_elapsed()
        if should_advance_track(mode, elapsed, self.track_duration):
            try:
                self.audio.stop()
            except Exception as error:
                self.on_error(error)
            self._reset()
            self.on_track_finished()
            return

        if mode != "playing" and elapsed >= PLAYBACK_START_GRACE_SECONDS:
            try:
                self.audio.stop()
                stop_error = None
            except Exception as error:
                stop_error = str(error)
            self._reset()
            self.on_early_stop(mode, elapsed, stop_error)
            return

        self._schedule_check(self._check_generation)

    def _schedule_check(self, generation) -> None:
        self.schedule(1000, lambda: self.check_music_end(generation))

    def _schedule_volume_apply(self, generation, attempts=40) -> None:
        self.schedule(
            25,
            lambda: self._apply_volume_when_ready(generation, attempts),
        )

    def _apply_volume_when_ready(self, generation, attempts) -> None:
        if generation != self._check_generation or not self.is_active:
            return
        try:
            volume = (
                self.volume_provider()
                if self.volume_provider is not None
                else self._volume
            )
            if self.audio.set_volume(volume):
                return
        except Exception as error:
            self.on_error(error)
            return
        if attempts > 1:
            self._schedule_volume_apply(generation, attempts - 1)
        else:
            self.on_error(
                RuntimeError(
                    "libVLC audio output did not accept the requested volume "
                    "after playback started"
                )
            )

    def _reset(self) -> None:
        self._check_generation += 1
        self.is_playing = False
        self.is_paused = False
        self.track_started_at = None
        self.track_elapsed_before_pause = 0.0
        self.track_duration = None
