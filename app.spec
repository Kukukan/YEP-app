from pathlib import Path

from PyInstaller.utils.hooks import collect_all

ffmpeg_datas, ffmpeg_binaries, ffmpeg_hiddenimports = collect_all("imageio_ffmpeg")
vlc_root = Path("vendor/vlc/vlc-3.0.21")
if not (vlc_root / "libvlc.dll").is_file():
    raise SystemExit(f"Missing bundled VLC runtime: {vlc_root}")

vlc_binaries = [
    (str(vlc_root / "libvlc.dll"), "vlc"),
    (str(vlc_root / "libvlccore.dll"), "vlc"),
]
vlc_plugin_categories = (
    "access",
    "audio_filter",
    "audio_mixer",
    "audio_output",
    "codec",
    "d3d11",
    "d3d9",
    "demux",
    "keystore",
    "logger",
    "misc",
    "packetizer",
    "stream_filter",
    "text_renderer",
    "video_chroma",
    "video_output",
)
vlc_datas = [
    *[
        (
            str(vlc_root / "plugins" / category),
            f"vlc/plugins/{category}",
        )
        for category in vlc_plugin_categories
    ],
    (str(vlc_root / "COPYING.txt"), "vlc"),
]

a = Analysis(
    ["app.py"],
    pathex=[],
    binaries=ffmpeg_binaries + vlc_binaries,
    datas=ffmpeg_datas + vlc_datas,
    hiddenimports=ffmpeg_hiddenimports + [
        "vlc",
        "yt_dlp.extractor.youtube",
        "yt_dlp.extractor.generic",
        "tests.runtime_smoke",
    ],
    hookspath=["hooks"],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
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
