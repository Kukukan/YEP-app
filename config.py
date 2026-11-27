"""Runtime paths for app data."""

import os


APP_DATA_DIR = os.path.abspath(os.getcwd())
MEDIA_DIR = os.path.join(APP_DATA_DIR, "media")
MUSIC_DIR = os.path.join(MEDIA_DIR, "music")
VIDEO_DIR = os.path.join(MEDIA_DIR, "videos")
