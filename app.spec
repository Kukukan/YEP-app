from PyInstaller.utils.hooks import collect_all

ffmpeg_datas, ffmpeg_binaries, ffmpeg_hiddenimports = collect_all("imageio_ffmpeg")

a = Analysis(
    ["app.py"],
    pathex=[],
    binaries=ffmpeg_binaries,
    datas=ffmpeg_datas,
    hiddenimports=ffmpeg_hiddenimports + [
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
