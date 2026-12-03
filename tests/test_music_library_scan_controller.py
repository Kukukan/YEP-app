import threading
import time
import unittest
from unittest.mock import Mock

from controllers.music_library_scan_controller import MusicLibraryScanController


class FakeScheduler:
    def __init__(self):
        self.pending = []
        self.cancelled = []

    def schedule(self, delay, callback):
        token = object()
        self.pending.append((token, callback))
        return token

    def cancel(self, token):
        self.cancelled.append(token)

    def run_next(self):
        _, callback = self.pending.pop(0)
        callback()


class MusicLibraryScanControllerTests(unittest.TestCase):
    def make_controller(self, library, scheduler, on_applied, on_error, on_complete):
        return MusicLibraryScanController(
            library,
            {},
            scheduler.schedule,
            scheduler.cancel,
            on_applied,
            on_error,
            on_complete,
            lambda: False,
        )

    @staticmethod
    def wait_for_result(controller):
        deadline = time.monotonic() + 2
        while controller._results.empty() and time.monotonic() < deadline:
            time.sleep(0.005)
        if controller._results.empty():
            raise AssertionError("Music scan did not publish a result")

    def test_publishes_scan_results_on_the_scheduler_thread(self):
        completed = threading.Event()
        library = Mock()
        library.scan_with_fingerprint.return_value = (
            {"session": ["track.mp3"]},
            {"session": [180]},
            (("session/track.mp3", 1, 10),),
        )
        scheduler = FakeScheduler()
        applied = Mock()
        on_complete = Mock(side_effect=completed.set)
        controller = self.make_controller(
            library,
            scheduler,
            applied,
            Mock(),
            on_complete,
        )

        controller.start()
        self.wait_for_result(controller)
        scheduler.run_next()

        applied.assert_called_once_with(
            {"session": ["track.mp3"]},
            {"session": [180]},
            (("session/track.mp3", 1, 10),),
        )
        self.assertTrue(completed.is_set())

    def test_discards_stale_results_and_restarts_the_scan(self):
        first_started = threading.Event()
        release_first = threading.Event()
        first_result_ready = threading.Event()
        second_result_ready = threading.Event()
        calls = []

        class BlockingLibrary:
            def scan_with_fingerprint(self, sessions):
                calls.append(len(calls) + 1)
                if len(calls) == 1:
                    first_started.set()
                    release_first.wait(2)
                    result = (
                        {"session": ["stale.mp3"]},
                        {"session": [180]},
                        None,
                    )
                    first_result_ready.set()
                    return result
                result = (
                    {"session": ["latest.mp3"]},
                    {"session": [200]},
                    None,
                )
                second_result_ready.set()
                return result

        scheduler = FakeScheduler()
        applied = Mock()
        on_complete = Mock()
        controller = self.make_controller(
            BlockingLibrary(),
            scheduler,
            applied,
            Mock(),
            on_complete,
        )

        controller.start()
        self.assertTrue(first_started.wait(1))
        controller.start()
        release_first.set()
        self.assertTrue(first_result_ready.wait(1))
        self.wait_for_result(controller)
        scheduler.run_next()

        self.assertTrue(second_result_ready.wait(1))
        self.wait_for_result(controller)
        scheduler.run_next()

        applied.assert_called_once_with(
            {"session": ["latest.mp3"]},
            {"session": [200]},
            None,
        )
        on_complete.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
