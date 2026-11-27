import io
import threading
import unittest

from controllers.video_controller import VideoPlaybackController
from services.video_service import VIDEO_FRAME_SIZE


class FakeVideoService:
    def __init__(self):
        self.stopped = []

    def start(self, path):
        return type(
            "FakeProcess",
            (),
            {
                "stdout": io.BytesIO(bytes(VIDEO_FRAME_SIZE * 2)),
                "poll": lambda self: 0,
            },
        )()

    def stop(self, process):
        self.stopped.append(process)


class ControlledStream:
    def __init__(self):
        self.read_count = 0
        self.second_read_started = threading.Event()
        self.release_second_read = threading.Event()

    def read(self, size):
        self.read_count += 1
        if self.read_count == 1:
            return bytes(size)
        if self.read_count == 2:
            self.second_read_started.set()
            if self.release_second_read.wait(timeout=2):
                return bytes(size)
        return b""


class ControlledVideoService(FakeVideoService):
    def __init__(self, stream):
        super().__init__()
        self.stream = stream

    def start(self, path):
        return type(
            "FakeProcess",
            (),
            {"stdout": self.stream, "poll": lambda self: 0},
        )()

    def stop(self, process):
        super().stop(process)
        if process is not None:
            self.stream.release_second_read.set()


class VideoPlaybackControllerTests(unittest.TestCase):
    def test_decodes_frames_and_reports_stream_end_via_scheduler(self):
        scheduled = []
        frames = []
        errors = []
        finished = []
        service = FakeVideoService()
        controller = VideoPlaybackController(
            service,
            lambda delay, callback: scheduled.append(callback),
            frames.append,
            lambda: errors.append("decode-error"),
            lambda: finished.append("finished"),
        )

        controller.start("background.mp4")
        controller._thread.join(timeout=2)
        self.assertFalse(controller._thread.is_alive())

        for callback in scheduled:
            callback()

        self.assertEqual(len(frames), 2)
        self.assertEqual(errors, [])
        self.assertEqual(finished, ["finished"])
        controller.stop()
        self.assertEqual(len(service.stopped), 2)

    def test_pause_backpressures_frame_reader_and_resume_continues(self):
        stream = ControlledStream()
        service = ControlledVideoService(stream)
        first_frame_scheduled = threading.Event()
        second_frame_scheduled = threading.Event()
        release_first_schedule = threading.Event()
        scheduled_count = []

        def schedule(delay, callback):
            scheduled_count.append(callback)
            if len(scheduled_count) == 1:
                first_frame_scheduled.set()
                release_first_schedule.wait(timeout=2)
            elif len(scheduled_count) == 2:
                second_frame_scheduled.set()

        controller = VideoPlaybackController(
            service,
            schedule,
            lambda frame: None,
            lambda: None,
        )
        controller.start("background.mp4")

        self.assertTrue(first_frame_scheduled.wait(2))
        self.assertTrue(controller.is_playing)
        controller.pause()
        self.assertTrue(controller.is_paused)
        release_first_schedule.set()
        self.assertFalse(stream.second_read_started.wait(0.1))

        controller.resume()
        self.assertTrue(controller.is_playing)
        self.assertTrue(stream.second_read_started.wait(2))
        stream.release_second_read.set()
        self.assertTrue(second_frame_scheduled.wait(2))

        controller.stop()
        controller._thread.join(timeout=2)
        self.assertFalse(controller._thread.is_alive())
        self.assertFalse(controller.is_playing)
        self.assertFalse(controller.is_paused)


if __name__ == "__main__":
    unittest.main()
