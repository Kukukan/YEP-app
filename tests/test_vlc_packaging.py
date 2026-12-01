import unittest
from pathlib import Path


class VlcPackagingTests(unittest.TestCase):
    def test_supported_audio_decoders_and_packetizers_are_packaged(self):
        root = Path(__file__).resolve().parents[1]
        spec = (root / "app.spec").read_text(encoding="utf-8")
        required = (
            "codec/libfaad_plugin.dll",
            "codec/libmpg123_plugin.dll",
            "codec/liba52_plugin.dll",
            "codec/libavcodec_plugin.dll",
            "codec/libopus_plugin.dll",
            "codec/libvorbis_plugin.dll",
            "codec/libflac_plugin.dll",
            "codec/libaraw_plugin.dll",
            "codec/liblpcm_plugin.dll",
            "packetizer/libpacketizer_mpeg4audio_plugin.dll",
            "packetizer/libpacketizer_mpegaudio_plugin.dll",
            "packetizer/libpacketizer_a52_plugin.dll",
            "packetizer/libpacketizer_dts_plugin.dll",
            "packetizer/libpacketizer_flac_plugin.dll",
        )
        plugin_root = root / "vendor" / "vlc" / "vlc-3.0.21" / "plugins"
        for plugin in required:
            with self.subTest(plugin=plugin):
                self.assertIn(f'"{plugin}"', spec)
                self.assertTrue((plugin_root / plugin).is_file())


if __name__ == "__main__":
    unittest.main()