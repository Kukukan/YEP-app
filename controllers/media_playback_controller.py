"""Coordinate audio playback with video transport and independent volumes."""

from typing import Callable, Optional

from controllers.playback_controller import PlaybackController
from services.media_volume_service import MediaVolumeService
from services.video_renderer import DisplayBounds, ProjectorRenderer


class MediaPlaybackController:
    def __init__(
        self,
        audio_playback: PlaybackController,
        video_renderer: ProjectorRenderer,
        volume_service: MediaVolumeService,
    ):
        self.audio_playback = audio_playback
        self.video_renderer = video_renderer
        self.volume_service = volume_service
        self.music_paused_for_video = False

    def start_video(
        self,
        path: str,
        bounds: Optional[DisplayBounds],
        preview_hwnd: int,
        repeat: bool = False,
        on_finished: Optional[Callable[[], None]] = None,
        on_error: Optional[Callable[[Exception], None]] = None,
        on_preview_error: Optional[Callable[[Exception], None]] = None,
        on_window_close: Optional[Callable[[], None]] = None,
    ) -> None:
        self.pause_music_for_video()
        if not self.video_renderer.available:
            raise RuntimeError(
                "Runtime libVLC không khả dụng. Hãy cài lại ứng dụng để "
                "khôi phục libvlc.dll và thư mục plugins."
            )
        self.volume_service.apply_volume("video")
        self.video_renderer.start(
            path,
            bounds,
            preview_hwnd,
            repeat=repeat,
            on_finished=on_finished,
            on_error=on_error,
            on_preview_error=on_preview_error,
            on_window_close=on_window_close,
        )

    def pause_music_for_video(self) -> bool:
        if not self.audio_playback.is_playing:
            return False
        self.audio_playback.pause()
        self.music_paused_for_video = True
        return True

    def pause_video(self) -> None:
        self.video_renderer.pause()

    def resume_video(self) -> None:
        self.video_renderer.resume()

    def stop_video(self, resume_music: bool = True) -> None:
        self.video_renderer.stop()
        if resume_music:
            self.resume_music_after_video()

    def resume_music_after_video(self) -> bool:
        if not self.music_paused_for_video:
            return False
        self.music_paused_for_video = False
        if not self.audio_playback.is_paused:
            return False
        self.volume_service.apply_volume("music")
        self.audio_playback.resume()
        return True

    def cancel_music_resume(self) -> None:
        self.music_paused_for_video = False
