import unittest

from services.media_volume_service import MediaVolumeService


class FakeAudioOutput:
    def __init__(self, available=True):
        self.available = available
        self.calls = []

    def set_volume(self, value):
        self.calls.append(value)
        return True


class FakeVideoOutput:
    def __init__(self):
        self.calls = []

    def set_volume(self, value):
        self.calls.append(value)


class MediaVolumeServiceTests(unittest.TestCase):
    def setUp(self):
        self.audio = FakeAudioOutput()
        self.video = FakeVideoOutput()
        self.service = MediaVolumeService(
            self.audio,
            self.video,
            music_volume=30,
            video_volume=50,
        )

    def test_routes_each_section_to_its_own_output(self):
        self.service.set_active_volume(44)
        self.service.select_section("video")
        self.service.set_active_volume(72)

        self.assertEqual(self.service.get_volume("music"), 45)
        self.assertEqual(self.service.get_volume("video"), 70)
        self.assertEqual(self.audio.calls, [0.45])
        self.assertEqual(self.video.calls, [0.7])

    def test_mute_restore_is_independent_for_each_section(self):
        self.service.select_section("video")
        self.service.toggle_active_mute()
        self.assertEqual(self.service.get_volume("video"), 0)
        self.assertEqual(self.service.toggle_active_mute(), 50)

        self.service.select_section("music")
        self.service.toggle_active_mute()
        self.assertEqual(self.service.get_volume("music"), 0)
        self.assertEqual(self.service.toggle_active_mute(), 30)

    def test_music_volume_is_cached_while_audio_output_is_unavailable(self):
        self.audio.available = False

        self.service.set_volume("music", 80)

        self.assertEqual(self.service.get_volume("music"), 80)
        self.assertEqual(self.audio.calls, [])

    def test_rejects_unknown_volume_sections(self):
        with self.assertRaises(ValueError):
            self.service.select_section("effects")


if __name__ == "__main__":
    unittest.main()
