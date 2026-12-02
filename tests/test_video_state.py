import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from ui.main_window import MainWindow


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

    def set_volume(self, value):
        self.calls.append(("set_volume", value))

    def start(
        self,
        path,
        bounds,
        preview_hwnd=None,
        repeat=False,
        on_finished=None,
        on_error=None,
        on_preview_error=None,
    ):
        self.calls.append(("start", path, bounds, preview_hwnd, repeat))
        self.on_finished = on_finished
        self.on_error = on_error
        self.on_preview_error = on_preview_error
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
        window.current_video_path = video_path
        window.current_video_index = 0 if video_path else None
        window.video_playlist = [video_path] if video_path else []
        window.video_state = "selected" if video_path else "idle"
        window._music_paused_for_video = False
        window._music_paused_for_external_audio = False
        window._external_audio_active = False
        window.video_replay_paths = set()
        window.playlist_replay_enabled = False
        window._video_generation = 0
        window._video_replay_callback = None
        window._closed = False
        window.root = SimpleNamespace(
            after=Mock(return_value="after-replay"),
            after_cancel=Mock(),
        )
        window.volume = 50
        window.projector_renderer = renderer or FakeRenderer()
        window.playback_controller = playback or FakePlaybackController()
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

        window._on_video_finished()

        self.assertEqual(window.video_state, "ended")
        self.assertEqual(self.latest_video_text(window), "Video đã kết thúc")
        statuses = [call.kwargs["text"] for call in window.status_label.config.call_args_list]
        self.assertEqual(statuses, ["● Video kết thúc • bấm Kế tiếp để phát video sau"])

    def test_start_error_returns_ready_control_and_resumes_only_owned_music(self):
        with tempfile.NamedTemporaryFile(suffix=".mp4") as video, patch(
            "ui.main_window.get_secondary_display_geometry",
            return_value=(1920, 0, 1920, 1080),
        ), patch("ui.main_window.messagebox.showerror"):
            playback = FakePlaybackController(playing=True)
            renderer = FakeRenderer(RuntimeError("decoder failed"))
            window = self.make_window(video.name, renderer, playback)

            window.play_video(video.name)

            self.assertEqual(window.video_state, "error")
            self.assertEqual(self.latest_button(window)["text"], "▶ Phát Video")
            self.assertEqual(playback.calls, ["pause", "resume"])
            self.assertFalse(window._music_paused_for_video)
            window.stop_video()
            self.assertEqual(playback.calls, ["pause", "resume"])

    def test_missing_secondary_display_uses_in_app_video_preview(self):
        with tempfile.NamedTemporaryFile(suffix=".mp4") as video, patch(
            "ui.main_window.get_secondary_display_geometry",
            return_value=None,
        ), patch("ui.main_window.messagebox.showerror") as showerror:
            window = self.make_window(video.name)

            window.play_video(video.name)

            start_call = next(
                call for call in window.projector_renderer.calls
                if call[0] == "start"
            )
            self.assertIsNone(start_call[2])
            self.assertEqual(start_call[3], 7373)
            self.assertEqual(window.video_state, "playing")
            self.assertEqual(window.video_label.grid_calls[-1], "hide")
            self.assertIn(
                "phát video trong ứng dụng",
                window.status_label.config.call_args.kwargs["text"],
            )
            showerror.assert_not_called()

            window.stop_video()

            self.assertEqual(window.video_label.grid_calls[-1], "show")
            self.assertEqual(self.latest_video_text(window), "Video đã dừng")

    def test_projector_start_also_shows_in_app_preview(self):
        with tempfile.NamedTemporaryFile(suffix=".mp4") as video, patch(
            "ui.main_window.get_secondary_display_geometry",
            return_value=(1920, 0, 1920, 1080),
        ):
            window = self.make_window(video.name)
            window.play_video(video.name)

            start_call = next(
                call for call in window.projector_renderer.calls
                if call[0] == "start"
            )
            self.assertEqual(start_call[3], 7373)
            self.assertGreater(window.video_preview_host.update_count, 0)
            self.assertEqual(window.video_state, "playing")
            self.assertTrue(window.projector_renderer.is_playing)
            self.assertEqual(window.video_label.grid_calls[-1], "hide")

    def test_user_stop_music_cancels_video_resume_ownership(self):
        playback = FakePlaybackController(paused=True)
        window = self.make_window(r"D:\media\clip.mp4", playback=playback)
        window._music_paused_for_video = True
        window.audio_service = SimpleNamespace(available=True)

        window.stop_music()
        window._on_video_finished()

        self.assertEqual(playback.calls, ["stop"])
        self.assertFalse(window._music_paused_for_video)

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

    def test_cancel_video_change_restores_previous_selection(self):
        first = r"D:\media\first.mp4"
        second = r"D:\media\second.mp4"
        window = self.make_window(first)
        window.video_playlist = [first, second]
        window.video_replay_paths.add(first)
        window.video_listbox.selection = (1,)

        with patch("ui.main_window.messagebox.askokcancel", return_value=False):
            window.on_video_select(None)

        self.assertEqual(window.current_video_path, first)
        self.assertEqual(window.current_video_index, 0)
        self.assertEqual(window.video_listbox.selection, (0,))
        self.assertEqual(window.video_replay_paths, {first})

    def test_confirm_change_keeps_replay_settings_independent(self):
        first = r"D:\media\first.mp4"
        second = r"D:\media\second.mp4"
        window = self.make_window(first)
        window.video_playlist = [first, second]
        window.video_replay_paths.add(first)

        with patch("ui.main_window.messagebox.askokcancel", return_value=True):
            window.next_video()

        self.assertEqual(window.current_video_path, second)
        self.assertFalse(window._is_current_video_replay_enabled())
        self.assertEqual(window.video_replay_paths, {first})
        window.toggle_video_replay()
        self.assertEqual(window.video_replay_paths, {first, second})

        with patch("ui.main_window.messagebox.askokcancel", return_value=True):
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
        window._music_paused_for_video = True

        window._stop_active_music()

        self.assertEqual(playback.calls, ["stop"])
        self.assertFalse(window._music_paused_for_video)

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
            window._music_paused_for_video = True
            window.video_state = "playing"

            window._on_video_finished(0, video.name)

            self.assertEqual(playback.calls, [])
            self.assertTrue(window._music_paused_for_video)

    def test_disabling_video_replay_between_rounds_cancels_restart_and_resumes_music(self):
        playback = FakePlaybackController(paused=True)
        window = self.make_window(r"D:\media\clip.mp4", playback=playback)
        window.video_replay_paths.add(window.current_video_path)
        window.video_state = "restarting"
        window._video_replay_callback = "after-replay"
        window._music_paused_for_video = True

        window.toggle_video_replay()

        self.assertNotIn(window.current_video_path, window.video_replay_paths)
        self.assertEqual(window.video_state, "ended")
        window.root.after_cancel.assert_called_once_with("after-replay")
        self.assertEqual(playback.calls, ["resume"])
        self.assertFalse(window._music_paused_for_video)


if __name__ == "__main__":
    unittest.main()
