from pathlib import Path

import imageio_ffmpeg
from PyInstaller.utils.hooks import collect_data_files

ffmpeg_exe = Path(imageio_ffmpeg.get_ffmpeg_exe())
if not ffmpeg_exe.is_file():
    raise SystemExit(f"Missing imageio-ffmpeg binary: {ffmpeg_exe}")

ffmpeg_binaries = [
    (str(ffmpeg_exe), "imageio_ffmpeg/binaries"),
]
yt_dlp_ejs_datas = collect_data_files("yt_dlp_ejs", includes=["**/*.js"])

vlc_root = Path("vendor/vlc/vlc-3.0.21")
if not (vlc_root / "libvlc.dll").is_file():
    raise SystemExit(f"Missing bundled VLC runtime: {vlc_root}")

vlc_binaries = [
    (str(vlc_root / "libvlc.dll"), "vlc"),
    (str(vlc_root / "libvlccore.dll"), "vlc"),
]
vlc_plugins = (
    "access/libfilesystem_plugin.dll",
    "audio_filter/libsamplerate_plugin.dll",
    "audio_filter/libscaletempo_plugin.dll",
    "audio_mixer/libfloat_mixer_plugin.dll",
    "audio_output/libmmdevice_plugin.dll",
    "audio_output/libwasapi_plugin.dll",
    "codec/libavcodec_plugin.dll",
    "codec/liba52_plugin.dll",
    "codec/libaraw_plugin.dll",
    "codec/libd3d11va_plugin.dll",
    "codec/libfaad_plugin.dll",
    "codec/libflac_plugin.dll",
    "codec/liblpcm_plugin.dll",
    "codec/libmpg123_plugin.dll",
    "codec/libopus_plugin.dll",
    "codec/libvorbis_plugin.dll",
    "demux/libes_plugin.dll",
    "demux/libmp4_plugin.dll",
    "keystore/libmemory_keystore_plugin.dll",
    "logger/libfile_logger_plugin.dll",
    "meta_engine/libtaglib_plugin.dll",
    "packetizer/libpacketizer_mpeg4audio_plugin.dll",
    "packetizer/libpacketizer_mpegaudio_plugin.dll",
    "packetizer/libpacketizer_a52_plugin.dll",
    "packetizer/libpacketizer_dts_plugin.dll",
    "packetizer/libpacketizer_flac_plugin.dll",
    "stream_filter/libcache_read_plugin.dll",
    "stream_filter/librecord_plugin.dll",
    "text_renderer/libfreetype_plugin.dll",
    "video_chroma/libswscale_plugin.dll",
    "video_chroma/libyuvp_plugin.dll",
    "video_output/libdirect3d11_plugin.dll",
    "video_output/libdrawable_plugin.dll",
    "video_output/libwinhibit_plugin.dll",
)
vlc_datas = [
    *[(str(vlc_root / "plugins" / plugin), f"vlc/plugins/{Path(plugin).parent}") for plugin in vlc_plugins],
    (str(vlc_root / "COPYING.txt"), "vlc"),
]

a = Analysis(
    ["app.py"],
    pathex=[],
    binaries=ffmpeg_binaries + vlc_binaries,
    datas=yt_dlp_ejs_datas + vlc_datas,
    hiddenimports=[
        "vlc",
        "controllers.download_controller",
        "services.music_download_service",
        "services.free_music_sources",
        "services.jamendo_source",
        "imageio_ffmpeg",
        "imageio_ffmpeg.binaries",
        "truststore",
        "certifi",
        "yt_dlp.compat._legacy",
        "yt_dlp.compat._deprecated",
        "yt_dlp.utils._legacy",
        "yt_dlp.utils._deprecated",
        "yt_dlp.extractor.youtube",
        "yt_dlp.extractor.generic",
    ],
    hookspath=["hooks"],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "tests",
        "truststore._macos",
        "truststore._openssl",
        "yt_dlp.extractor._extractors",
        "Cryptodome",
        "brotli",
        "requests",
        "urllib3",
        "websockets",
        "secretstorage",
        "curl_cffi",
        "sqlite3",
        "_sqlite3",
    ],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="YEP-Music-Controller",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
)
