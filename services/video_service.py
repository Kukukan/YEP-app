import os
import shutil
import subprocess
from typing import Optional, Protocol


VIDEO_WIDTH = 520
VIDEO_HEIGHT = 260
VIDEO_FRAME_SIZE = VIDEO_WIDTH * VIDEO_HEIGHT * 3


class VideoPlayer(Protocol):
    ffmpeg_path: Optional[str]

    def start(self, path: str): ...

    def stop(self, process) -> None: ...


def get_ffmpeg_path():
    path = shutil.which("ffmpeg")
    if path:
        return path
    try:
        import imageio_ffmpeg

        bundled_path = imageio_ffmpeg.get_ffmpeg_exe()
        if bundled_path and os.path.exists(bundled_path):
            return bundled_path
    except Exception:
        pass
    return None


def read_video_frame(stream):
    frame = bytearray()
    while len(frame) < VIDEO_FRAME_SIZE:
        chunk = stream.read(VIDEO_FRAME_SIZE - len(frame))
        if not chunk:
            return None
        frame.extend(chunk)
    return f"P6\n{VIDEO_WIDTH} {VIDEO_HEIGHT}\n255\n".encode("ascii") + frame


class VideoPlaybackService:
    def __init__(self, ffmpeg_path=None):
        self.ffmpeg_path = ffmpeg_path or get_ffmpeg_path()

    def start(self, path: str):
        if not self.ffmpeg_path:
            raise RuntimeError("ffmpeg is unavailable")
        if not path or not os.path.exists(path):
            raise FileNotFoundError(path)

        command = [
            self.ffmpeg_path,
            "-hide_banner",
            "-loglevel",
            "error",
            "-nostdin",
            "-re",
            "-stream_loop",
            "-1",
            "-i",
            path,
            "-an",
            "-vf",
            f"scale={VIDEO_WIDTH}:{VIDEO_HEIGHT},fps=30",
            "-pix_fmt",
            "rgb24",
            "-f",
            "rawvideo",
            "pipe:1",
        ]
        return subprocess.Popen(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            bufsize=VIDEO_FRAME_SIZE,
        )

    def stop(self, process) -> None:
        if process and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
