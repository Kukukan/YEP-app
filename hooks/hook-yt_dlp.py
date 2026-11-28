from PyInstaller.utils.hooks import collect_data_files


hiddenimports = [
    "yt_dlp.compat._legacy",
    "yt_dlp.compat._deprecated",
    "yt_dlp.utils._legacy",
    "yt_dlp.utils._deprecated",
    "certifi",
]

datas = collect_data_files("yt_dlp_ejs", includes=["**/*.js"])
