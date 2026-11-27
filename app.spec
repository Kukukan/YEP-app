from PyInstaller.utils.hooks import collect_all

yt_dlp_datas, yt_dlp_binaries, yt_dlp_hiddenimports = collect_all("yt_dlp")
ffmpeg_datas, ffmpeg_binaries, ffmpeg_hiddenimports = collect_all("imageio_ffmpeg")

a = Analysis(
    ["app.py"],
    pathex=[],
    binaries=yt_dlp_binaries + ffmpeg_binaries,
    datas=yt_dlp_datas + ffmpeg_datas,
    hiddenimports=yt_dlp_hiddenimports + ffmpeg_hiddenimports + ["tests.runtime_smoke"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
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
