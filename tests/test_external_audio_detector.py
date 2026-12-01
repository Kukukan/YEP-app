import unittest

from services.external_audio_detector import (
    AudioSessionDetectionError,
    WindowsAudioSessionDetector,
)


class ExternalAudioDetectorTests(unittest.TestCase):
    def test_detects_audio_from_another_process(self):
        detector = WindowsAudioSessionDetector(
            process_id=42,
            active_process_ids_provider=lambda: [0, 42, 84],
        )

        self.assertTrue(detector.has_external_audio())

    def test_ignores_system_and_own_process_sessions(self):
        detector = WindowsAudioSessionDetector(
            process_id=42,
            active_process_ids_provider=lambda: [0, 42],
        )

        self.assertFalse(detector.has_external_audio())

    def test_propagates_audio_session_errors(self):
        def fail_to_enumerate():
            raise AudioSessionDetectionError("Core Audio unavailable")

        detector = WindowsAudioSessionDetector(
            active_process_ids_provider=fail_to_enumerate,
        )

        with self.assertRaisesRegex(
            AudioSessionDetectionError,
            "Core Audio unavailable",
        ):
            detector.has_external_audio()


if __name__ == "__main__":
    unittest.main()
