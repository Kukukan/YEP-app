import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from controllers.media_playback_controller import MediaPlaybackController
from controllers.playback_controller import PlaybackController
from services.media_volume_service import MediaVolumeService
from ui.main_window import MainWindow


class FakeVolumeAwareAudio:
    available = True

    def __init__(self):
        self.mode = "stopped"
        self.volume = 0.5
        self.volume_ready = False

    def load(self, path):
        self.mode = "stopped"

    def play(self):
        self.mode = "playing"

    def pause(self):
        self.mode = "paused"

    def unpause(self):
        self.mode = "playing"

    def stop(self):
        self.mode = "stopped"

    def set_volume(self, value):
        if not self.volume_ready:
            return False
        self.volume = value
        return True

    def get_mode(self):
        return self.mode


class FakeRenderer:
    def __init__(self, fail_on_start=None):
        self.available = True
        self.is_playing = False
        self.is_paused = False
        self.fail_on_start = fail_on_start
        self.calls = []
        self.on_finished = None
        self.on_error = None
        self.on_preview_error = None
        self.on_window_close = None

    def set_volume(self, value):
        self.calls.append(("set_volume", value))

    def start(
        self,
        path,
        bounds,
        preview_hwnd,
        repeat=False,
        on_finished=None,
        on_error=None,
        on_preview_error=None,
        on_window_close=None,
    ):
        self.calls.append(("start", path, bounds, preview_hwnd, repeat))
        self.on_finished = on_finished
        self.on_error = on_error
        self.on_preview_error = on_preview_error
        self.on_window_close = on_window_close
        if self.fail_on_start:
            raise self.fail_on_start
        self.is_playing = True
        self.is_paused = False

    def pause(self):
        self.calls.append(("pause",))
        self.is_playing = False
        self.is_paused = True

    def resume(self):
        self.calls.append(("resume",))
        self.is_playing = True
        self.is_paused = False

    def stop(self):
        self.calls.append(("stop",))
        self.is_playing = False
        self.is_paused = False


class FakePlaybackController:
    def __init__(self, playing=False, paused=False):
        self.is_playing = playing
        self.is_paused = paused
        self.calls = []

    @property
    def is_active(self):
        return self.is_playing or self.is_paused

    def pause(self):
        self.calls.append("pause")
        self.is_playing = False
        self.is_paused = True

    def resume(self):
        self.calls.append("resume")
        self.is_playing = True
        self.is_paused = False

    def stop(self):
        self.calls.append("stop")
        self.is_playing = False
        self.is_paused = False


class FakeListbox:
    def __init__(self):
        self.items = []
        self.selection = ()

    def delete(self, first, last):
        self.items.clear()
        self.selection = ()

    def insert(self, index, value):
        self.items.append(value)

    def select_set(self, index):
        self.selection = (index,)

    def curselection(self):
        return self.selection

    def activate(self, index):
        pass


class FakePreviewHost:
    def __init__(self, hwnd=7373):
        self.hwnd = hwnd
        self.update_count = 0

    def update_idletasks(self):
        self.update_count += 1

    def winfo_id(self):
        return self.hwnd


class FakeVideoLabel:
    def __init__(self):
        self.config = Mock()
        self.image = None
        self.grid_calls = []

    def grid(self):
        self.grid_calls.append("show")

    def grid_remove(self):
        self.grid_calls.append("hide")


class VideoStateTests(unittest.TestCase):
    def make_window(self, video_path=None, renderer=None, playback=None):
        window = MainWindow.__new__(MainWindow)
        window.current_session = "khai_mac"
        window.current_track_idx = 0
        window.get_track_title = Mock(return_value="Test track")
        window.current_video_path = video_path
        window.current_video_index = 0 if video_path else None
        window.video_playlist = [video_path] if video_path else []
        window._active_video_path = None
        window.video_state = "selected" if video_path else "idle"
        window.video_replay_paths = set()
        window.playlist_replay_enabled = False
        window._video_generation = 0
        window._video_replay_callback = None
        window._closed = False
        window.root = SimpleNamespace(
            after=Mock(return_value="after-replay"),
            after_cancel=Mock(),
        )
        window.projector_renderer = renderer or FakeRenderer()
        window.audio_service = SimpleNamespace(
            available=True,
            set_volume=Mock(return_value=True),
        )
        window.volume_service = MediaVolumeService(
            window.audio_service,
            window.projector_renderer,
        )
        window.playback_controller = playback or FakePlaybackController()
        window.media_playback_controller = MediaPlaybackController(
            window.playback_controller,
            window.projector_renderer,
            window.volume_service,
        )
        window.video_preview_host = FakePreviewHost()
        window.video_label = FakeVideoLabel()
        window.video_toggle_btn = SimpleNamespace(config=Mock())
        window.video_replay_btn = SimpleNamespace(config=Mock())
        window.playlist_replay_btn = SimpleNamespace(config=Mock())
        window.play_btn = SimpleNamespace(config=Mock())
        window.now_playing = SimpleNamespace(config=Mock())
        window.status_label = SimpleNamespace(config=Mock())
        window.video_listbox = FakeListbox()
        window._updating_video_list = False
        return window

    def test_switching_volume_section_refreshes_panel_without_changing_volume(self):
        window = self.make_window()
        window.music_volume = 72
        window.video_volume = 38
        window.projector_renderer.calls.clear()
        window.volume_title_label = SimpleNamespace(config=Mock())
        window.volume_label = SimpleNamespace(config=Mock())

        class CallbackScale:
            def __init__(self):
                self.value = None

            def set(self, value):
                self.value = value
                window.set_volume(value)

        window.volume_slider = CallbackScale()

        window._select_volume_section("video")

        window.volume_title_label.config.assert_called_with(
            text="🔊  ÂM LƯỢNG VIDEO"
        )
        window.volume_label.config.assert_any_call(text="38%")
        self.assertEqual(window.volume_slider.value, 38)
        self.assertEqual(window.music_volume, 72)
        self.assertEqual(window.video_volume, 38)
        self.assertEqual(window.projector_renderer.calls, [])

        window.set_volume(44)
        self.assertEqual(window.video_volume, 45)
        self.assertEqual(window.projector_renderer.calls, [("set_volume", 0.45)])

        window._select_volume_section("music")
        window.volume_title_label.config.assert_called_with(
            text="🔊  ÂM LƯỢNG NHẠC"
        )
        window.volume_label.config.assert_any_call(text="72%")
        self.assertEqual(window.volume_slider.value, 72)
        self.assertEqual(window.video_volume, 45)

    def test_switching_session_refreshes_music_volume_panel(self):
        window = self.make_window()
        window.music_volume = 30
        window._stop_active_music = Mock()
        window.update_session_ui = Mock()
        window._set_music_control_text = Mock()
        window.set_status = Mock()
        window.volume_title_label = SimpleNamespace(config=Mock())
        window.volume_label = SimpleNamespace(config=Mock())
        window.volume_slider = SimpleNamespace(set=Mock())

        window.switch_session("trao_thuong")

        self.assertEqual(window.music_volume, 55)
        window.volume_label.config.assert_any_call(text="55%")
        window.volume_slider.set.assert_called_once_with(55)
        self.assertEqual(window.video_volume, 50)
        self.assertEqual(window.projector_renderer.calls, [])

    def latest_video_text(self, window):
        return window.video_label.config.call_args.kwargs["text"]

    def latest_button(self, window):
        return window.video_toggle_btn.config.call_args.kwargs

    def test_playlist_initialization_only_uses_no_video_text_when_empty(self):
        selected = self.make_window(r"D:\media\PUXS2601.MP4")
        selected.refresh_video_playlist_ui()
        self.assertEqual(selected.video_state, "selected")
        self.assertEqual(self.latest_video_text(selected), "Đã chọn: PUXS2601.MP4")

        empty = self.make_window()
        empty.refresh_video_playlist_ui()
        self.assertEqual(empty.video_state, "idle")
        self.assertEqual(self.latest_video_text(empty), "Chưa có video")

    def test_programmatic_video_list_selection_keeps_music_as_default(self):
        first = r"D:\media\first.mp4"
        second = r"D:\media\second.mp4"
        window = self.make_window(first)
        window.video_playlist = [first, second]
        window.video_listbox.select_set(0)

        window.on_video_select(None)

        self.assertEqual(window._active_volume_section(), "music")

        window.video_listbox.select_set(1)
        window.on_video_select(None)

        self.assertEqual(window._active_volume_section(), "video")
        self.assertEqual(window.current_video_path, second)

    def test_control_panel_status_tracks_video_and_restores_music_status(self):
        video_path = r"D:\media\intro.mp4"
        music_status = "Đã chọn: Nhạc khai mạc\nBấm ▶ PHÁT NHẠC để phát"
        window = self.make_window(video_path)
        window._music_control_text = music_status

        window._select_volume_section("video")
        window.now_playing.config.assert_called_with(
            text=(
                "Đã chọn VIDEO:\nintro.mp4\n"
                "Dùng nút Phát Video bên trái"
            )
        )

        window.video_state = "playing"
        window._active_video_path = video_path
        window._present_video_state()
        window.now_playing.config.assert_called_with(
            text="Đang phát VIDEO:\nintro.mp4"
        )

        window._select_volume_section("music")
        window.now_playing.config.assert_called_with(text=music_status)

    def test_selected_starting_playing_paused_playing_stopped_presentation(self):
        with tempfile.NamedTemporaryFile(suffix=".mp4") as video, patch(
            "ui.main_window.get_secondary_display_geometry",
            return_value=(1920, 0, 1920, 1080),
        ):
            window = self.make_window(video.name)
            observed_states = []
            original_present = window._present_video_state

            def record_state(detail=None):
                observed_states.append(window.video_state)
                original_present(detail)

            window._present_video_state = record_state
            window.play_video(video.name)
            self.assertEqual(observed_states[-1], "starting")
            self.assertEqual(window.video_state, "playing")
            self.assertNotIn("stopped", observed_states)
            self.assertEqual(self.latest_button(window)["text"], "⏸ Tạm dừng Video")
            start_call = next(
                call for call in window.projector_renderer.calls
                if call[0] == "start"
            )
            self.assertEqual(start_call[2], (1920, 0, 1920, 1080))
            self.assertEqual(start_call[3], 7373)
            self.assertFalse(start_call[4])
            self.assertEqual(window.video_label.grid_calls[-1], "hide")

            window.toggle_video_playback()
            self.assertEqual(window.video_state, "paused")
            self.assertEqual(self.latest_button(window)["text"], "▶ Tiếp tục Video")

            window.toggle_video_playback()
            self.assertEqual(window.video_state, "playing")
            self.assertEqual(self.latest_button(window)["text"], "⏸ Tạm dừng Video")

            window.stop_video()
            self.assertEqual(window.video_state, "stopped")
            self.assertEqual(self.latest_video_text(window), "Video đã dừng")
            self.assertEqual(self.latest_button(window)["text"], "▶ Phát Video")
            statuses = [call.kwargs["text"] for call in window.status_label.config.call_args_list]
            self.assertIn("● Đã dừng video", statuses)
            self.assertNotIn("● Đã dừng VIDEO", statuses)

    def test_natural_end_has_no_intermediate_user_stop_status(self):
        window = self.make_window(r"D:\media\clip.mp4")
        window.projector_renderer.is_playing = True
        window.video_state = "playing"
        window.volume_service.select_section("video")
        window.music_volume = 30
        window.video_volume = 65

        window._on_video_finished()

        self.assertEqual(window.video_state, "ended")
        self.assertEqual(window._active_volume_section(), "music")
        self.assertEqual(self.latest_video_text(window), "Video đã kết thúc")
        statuses = [call.kwargs["text"] for call in window.status_label.config.call_args_list]
        self.assertEqual(statuses, ["● Video kết thúc • bấm Kế tiếp để phát video sau"])

    def test_stopping_video_restores_music_volume_and_volume_controls(self):
        video_path = r"D:\media\clip.mp4"
        playback = FakePlaybackController(paused=True)
        window = self.make_window(video_path, playback=playback)
        window.volume_service.select_section("video")
        window.music_volume = 30
        window.video_volume = 65
        window.video_state = "playing"
        window._active_video_path = video_path
        window.media_playback_controller.music_paused_for_video = True
        window.audio_service.set_volume.reset_mock()
        window.volume_title_label = SimpleNamespace(config=Mock())
        window.volume_label = SimpleNamespace(config=Mock())

        class CallbackScale:
            def __init__(self):
                self.value = None

            def set(self, value):
                self.value = value
                window.set_volume(value)

        window.volume_slider = CallbackScale()

        window.set_volume(70)
        self.assertEqual(window.video_volume, 70)
        self.assertEqual(window.music_volume, 30)
        self.assertEqual(window.audio_service.set_volume.call_count, 0)

        window.stop_video()

        self.assertEqual(window._active_volume_section(), "music")
        self.assertEqual(window.volume_slider.value, 30)
        window.volume_title_label.config.assert_called_with(
            text="🔊  ÂM LƯỢNG NHẠC"
        )
        self.assertEqual(window.video_volume, 70)
        self.assertEqual(window.music_volume, 30)
        window.audio_service.set_volume.assert_called_once_with(0.3)
        self.assertEqual(playback.calls, ["resume"])

    def test_video_stop_resume_keeps_latest_music_volume_after_pending_retry(self):
        with tempfile.NamedTemporaryFile(suffix=".mp4") as video, patch(
            "ui.main_window.get_secondary_display_geometry",
            return_value=None,
        ):
            window = self.make_window(video.name)
            audio = FakeVolumeAwareAudio()
            scheduled = []
            window.audio_service = audio
            window.volume_service = MediaVolumeService(
                audio,
                window.projector_renderer,
                music_volume=30,
            )
            window.playback_controller = PlaybackController(
                audio,
                lambda delay, callback: scheduled.append((delay, callback)),
                Mock(),
                Mock(),
                Mock(),
                volume_provider=lambda: window.music_volume / 100.0,
            )
            window.media_playback_controller = MediaPlaybackController(
                window.playback_controller,
                window.projector_renderer,
                window.volume_service,
            )
            window.playback_controller.start("track.mp3", 0.3, 180)
            delayed_volume_retry = next(
                callback for delay, callback in scheduled if delay == 25
            )

            window.play_video(video.name)
            self.assertEqual(audio.mode, "paused")
            audio.volume_ready = True
            window.volume_service.set_volume("music", 45)

            window.stop_video()
            delayed_volume_retry()

        self.assertEqual(audio.mode, "playing")
        self.assertEqual(audio.volume, 0.45)
        self.assertEqual(window._active_volume_section(), "music")

    def test_start_error_returns_ready_control_and_resumes_only_owned_music(self):
        with tempfile.NamedTemporaryFile(suffix=".mp4") as video, patch(
            "ui.main_window.messagebox.showerror"
        ), patch(
            "ui.main_window.get_secondary_display_geometry",
            return_value=(1920, 0, 1920, 1080),
        ):
            playback = FakePlaybackController(playing=True)
            renderer = FakeRenderer(RuntimeError("decoder failed"))
            window = self.make_window(video.name, renderer, playback)

            window.play_video(video.name)

            self.assertEqual(window.video_state, "error")
            self.assertEqual(self.latest_button(window)["text"], "▶ Phát Video")
            self.assertEqual(playback.calls, ["pause", "resume"])
            self.assertFalse(
                window.media_playback_controller.music_paused_for_video
            )
            window.stop_video()
            self.assertEqual(playback.calls, ["pause", "resume"])

    def test_secondary_display_receives_video_and_app_keeps_preview(self):
        bounds = (1920, 0, 1920, 1080)
        with tempfile.NamedTemporaryFile(suffix=".mp4") as video, patch(
            "ui.main_window.get_secondary_display_geometry",
            return_value=bounds,
        ):
            window = self.make_window(video.name)

            window.play_video(video.name)

            start_call = next(
                call for call in window.projector_renderer.calls
                if call[0] == "start"
            )
            self.assertEqual(start_call[2], bounds)
            self.assertEqual(start_call[3], 7373)
            self.assertEqual(window.video_state, "playing")
            self.assertEqual(window.video_label.grid_calls[-1], "hide")
            self.assertIn(
                "màn hình phụ",
                window.status_label.config.call_args.kwargs["text"],
            )

    def test_no_secondary_display_uses_only_app_preview(self):
        with tempfile.NamedTemporaryFile(suffix=".mp4") as video, patch(
            "ui.main_window.get_secondary_display_geometry",
            return_value=None,
        ):
            window = self.make_window(video.name)
            window.play_video(video.name)

            start_call = next(
                call for call in window.projector_renderer.calls
                if call[0] == "start"
            )
            self.assertIsNone(start_call[2])
            self.assertEqual(start_call[3], 7373)
            self.assertGreater(window.video_preview_host.update_count, 0)
            self.assertEqual(window.video_state, "playing")
            self.assertTrue(window.projector_renderer.is_playing)
            self.assertEqual(window.video_label.grid_calls[-1], "hide")

    def test_closing_projector_output_stops_video_and_resumes_music(self):
        with tempfile.NamedTemporaryFile(suffix=".mp4") as video, patch(
            "ui.main_window.get_secondary_display_geometry",
            return_value=(1920, 0, 1920, 1080),
        ):
            playback = FakePlaybackController(playing=True)
            window = self.make_window(video.name, playback=playback)

            window.play_video(video.name)
            window.projector_renderer.on_window_close()

            self.assertEqual(window.video_state, "stopped")
            self.assertFalse(
                window.media_playback_controller.music_paused_for_video
            )
            self.assertEqual(playback.calls, ["pause", "resume"])

    def test_user_stop_music_cancels_video_resume_ownership(self):
        playback = FakePlaybackController(paused=True)
        window = self.make_window(r"D:\media\clip.mp4", playback=playback)
        window.media_playback_controller.music_paused_for_video = True
        window.audio_service = SimpleNamespace(available=True)

        window.stop_music()
        window._on_video_finished()

        self.assertEqual(playback.calls, ["stop"])
        self.assertFalse(
            window.media_playback_controller.music_paused_for_video
        )

    def test_video_state_is_source_of_truth_for_toggle(self):
        renderer = FakeRenderer()
        renderer.is_playing = True
        window = self.make_window(r"D:\media\clip.mp4", renderer=renderer)
        window.video_state = "selected"

        with patch.object(window, "play_video") as play_video:
            window.toggle_video_playback()

        play_video.assert_called_once_with(r"D:\media\clip.mp4")
        self.assertNotIn(("pause",), renderer.calls)

    def test_previous_next_only_change_selection(self):
        renderer = FakeRenderer()
        window = self.make_window(r"D:\media\first.mp4", renderer=renderer)
        window.video_playlist = [
            r"D:\media\first.mp4",
            r"D:\media\second.mp4",
        ]

        window.next_video()

        self.assertEqual(window.current_video_index, 1)
        self.assertEqual(window.current_video_path, r"D:\media\second.mp4")
        self.assertEqual(window.video_state, "selected")
        self.assertEqual(self.latest_video_text(window), "Đã chọn: second.mp4")
        self.assertFalse(any(call[0] == "start" for call in renderer.calls))

    def test_selecting_next_video_does_not_interrupt_current_output(self):
        first = r"D:\media\first.mp4"
        second = r"D:\media\second.mp4"
        renderer = FakeRenderer()
        renderer.is_playing = True
        window = self.make_window(first, renderer=renderer)
        window.video_playlist = [first, second]
        window._active_video_path = first
        window.video_state = "playing"

        window.next_video()

        self.assertEqual(window.current_video_path, second)
        self.assertEqual(window.current_video_index, 1)
        self.assertEqual(window._active_video_path, first)
        self.assertEqual(window.video_state, "playing")
        self.assertNotIn(("stop",), renderer.calls)

    def test_playing_selected_video_switches_program_output(self):
        with tempfile.NamedTemporaryFile(suffix=".mp4") as first_video, \
            tempfile.NamedTemporaryFile(suffix=".mp4") as second_video:
            renderer = FakeRenderer()
            renderer.is_playing = True
            window = self.make_window(first_video.name, renderer=renderer)
            window.video_playlist = [first_video.name, second_video.name]
            window._active_video_path = first_video.name
            window.video_state = "playing"

            window.next_video()
            window.toggle_video_playback()

            starts = [
                call for call in renderer.calls
                if call[0] == "start"
            ]
            self.assertEqual(starts[-1][1], second_video.name)
            self.assertEqual(window._active_video_path, second_video.name)
            self.assertEqual(window.video_state, "playing")

    def test_video_replay_settings_stay_attached_to_selected_clip(self):
        first = r"D:\media\first.mp4"
        second = r"D:\media\second.mp4"
        window = self.make_window(first)
        window.video_playlist = [first, second]
        window.video_replay_paths.add(first)

        window.next_video()

        self.assertEqual(window.current_video_path, second)
        self.assertFalse(window._is_current_video_replay_enabled())
        self.assertEqual(window.video_replay_paths, {first})
        window.toggle_video_replay()
        self.assertEqual(window.video_replay_paths, {first, second})

        window.previous_video()

        self.assertEqual(window.current_video_path, first)
        self.assertTrue(window._is_current_video_replay_enabled())

    def test_stop_does_not_clear_replay_and_toggle_does(self):
        path = r"D:\media\clip.mp4"
        window = self.make_window(path)
        window.video_replay_paths.add(path)
        window.video_state = "playing"

        window.stop_video()

        self.assertIn(path, window.video_replay_paths)
        window.toggle_video_replay()
        self.assertNotIn(path, window.video_replay_paths)

    def test_track_or_session_change_cancels_video_resume_ownership(self):
        playback = FakePlaybackController(paused=True)
        window = self.make_window(r"D:\media\clip.mp4", playback=playback)
        window.media_playback_controller.music_paused_for_video = True

        window._stop_active_music()

        self.assertEqual(playback.calls, ["stop"])
        self.assertFalse(
            window.media_playback_controller.music_paused_for_video
        )

    def test_video_replay_schedules_once_and_stale_callback_is_ignored(self):
        with tempfile.NamedTemporaryFile(suffix=".mp4") as video:
            window = self.make_window(video.name)
            window.video_replay_paths.add(video.name)
            window.video_state = "playing"

            window._on_video_finished(0, video.name)

            window.root.after.assert_called_once()
            callback = window.root.after.call_args.args[1]
            window._video_generation += 1
            with patch.object(window, "play_video") as play_video:
                callback()
            play_video.assert_not_called()

    def test_video_replay_keeps_owned_music_paused_between_rounds(self):
        with tempfile.NamedTemporaryFile(suffix=".mp4") as video:
            playback = FakePlaybackController(paused=True)
            window = self.make_window(video.name, playback=playback)
            window.video_replay_paths.add(video.name)
            window.media_playback_controller.music_paused_for_video = True
            window.video_state = "playing"

            window._on_video_finished(0, video.name)

            self.assertEqual(playback.calls, [])
            self.assertTrue(
                window.media_playback_controller.music_paused_for_video
            )

    def test_disabling_video_replay_between_rounds_cancels_restart_and_resumes_music(self):
        playback = FakePlaybackController(paused=True)
        window = self.make_window(r"D:\media\clip.mp4", playback=playback)
        window.video_replay_paths.add(window.current_video_path)
        window.video_state = "restarting"
        window._video_replay_callback = "after-replay"
        window.media_playback_controller.music_paused_for_video = True

        window.toggle_video_replay()

        self.assertNotIn(window.current_video_path, window.video_replay_paths)
        self.assertEqual(window.video_state, "ended")
        window.root.after_cancel.assert_called_once_with("after-replay")
        self.assertEqual(playback.calls, ["resume"])
        self.assertFalse(
            window.media_playback_controller.music_paused_for_video
        )


if __name__ == "__main__":
    unittest.main()
