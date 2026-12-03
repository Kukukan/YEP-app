"""Route independent music and video volume controls to their outputs."""

from typing import Literal, Protocol

VolumeSection = Literal["music", "video"]


class AudioVolumeOutput(Protocol):
    @property
    def available(self) -> bool: ...

    def set_volume(self, value: float) -> bool: ...


class VideoVolumeOutput(Protocol):
    def set_volume(self, value: float) -> None: ...


class MediaVolumeService:
    """Own per-media volume state and apply it to the matching output."""

    VOLUME_STEP = 5

    def __init__(
        self,
        audio_output: AudioVolumeOutput,
        video_output: VideoVolumeOutput,
        music_volume: int = 50,
        video_volume: int = 50,
    ):
        self._audio_output = audio_output
        self._video_output = video_output
        self._active_section: VolumeSection = "music"
        self._volumes = {
            "music": self._bound(music_volume),
            "video": self._bound(video_volume),
        }
        self._previous_volumes = {
            section: volume or 50
            for section, volume in self._volumes.items()
        }

    @property
    def active_section(self) -> VolumeSection:
        return self._active_section

    def select_section(self, section: VolumeSection) -> None:
        self._validate_section(section)
        self._active_section = section

    def get_volume(self, section: VolumeSection) -> int:
        self._validate_section(section)
        return self._volumes[section]

    def set_volume(self, section: VolumeSection, value: int) -> int:
        self._validate_section(section)
        volume = self._bound(value)
        self._volumes[section] = volume
        self.apply_volume(section)
        return volume

    def set_active_volume(self, value: int) -> int:
        return self.set_volume(self._active_section, self._normalize(value))

    def change_active_volume(self, delta: int) -> int:
        current = self.get_volume(self._active_section)
        return self.set_active_volume(max(0, min(100, current + delta)))

    def toggle_active_mute(self) -> int:
        section = self._active_section
        current = self.get_volume(section)
        if current:
            self._previous_volumes[section] = current
            return self.set_volume(section, 0)
        return self.set_volume(section, self._previous_volumes[section] or 50)

    def apply_volume(self, section: VolumeSection) -> None:
        self._validate_section(section)
        value = self.get_volume(section) / 100.0
        if section == "music":
            if self._audio_output.available:
                self._audio_output.set_volume(value)
            return
        self._video_output.set_volume(value)

    @classmethod
    def _normalize(cls, value: int) -> int:
        bounded = cls._bound(value)
        return round(bounded / cls.VOLUME_STEP) * cls.VOLUME_STEP

    @staticmethod
    def _bound(value: int) -> int:
        return max(0, min(100, int(value)))

    @staticmethod
    def _validate_section(section: str) -> None:
        if section not in ("music", "video"):
            raise ValueError(f"Unknown volume section: {section}")
