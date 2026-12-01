from PyInstaller.utils.hooks import collect_data_files, is_module_satisfies


datas = collect_data_files(
    "imageio_ffmpeg",
    subdir="binaries",
    excludes=["README.md"],
)

if is_module_satisfies("imageio_ffmpeg >= 0.5.0"):
    hiddenimports = ["imageio_ffmpeg.binaries"]
