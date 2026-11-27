import io
import unittest

from controllers.video_controller import VideoPlaybackController
from services.video_service import VIDEO_FRAME_SIZE


class FakeVideoService:
    def __init__(self):
        self.stopped = []

    def start(self, path):
        return type("FakeProcess", (), {"stdout": io.BytesIO(bytes(VIDEO_FRAME_SIZE * 2))})()

    def stop(self, process):
        self.stopped.append(process)


class VideoPlaybackControllerTests(unittest.TestCase):
    def test_decodes_frames_and_reports_stream_end_via_scheduler(self):
        scheduled = []
        frames = []
        errors = []
        service = FakeVideoService()
        controller = VideoPlaybackController(
            service,
            lambda delay, callback: scheduled.append(callback),
            frames.append,
            lambda: errors.append("decode-error"),
        )

        controller.start("background.mp4")
        controller._thread.join(timeout=2)
        self.assertFalse(controller._thread.is_alive())

        for callback in scheduled:
            callback()

        self.assertEqual(len(frames), 2)
        self.assertEqual(errors, ["decode-error"])
        controller.stop()
        self.assertEqual(len(service.stopped), 2)


if __name__ == "__main__":
    unittest.main()
