import os
import shutil
import subprocess
import tempfile
from typing import Optional, Protocol


VIDEO_WIDTH = 1280
VIDEO_HEIGHT = 720
VIDEO_FRAME_SIZE = VIDEO_WIDTH * VIDEO_HEIGHT * 3


class VideoPlayer(Protocol):
    ffmpeg_path: Optional[str]

    def start(self, path: str): ...

    def extract_audio(self, path: str) -> Optional[str]: ...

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
            "-i",
            path,
            "-an",
            "-vf",
            (
                f"scale={VIDEO_WIDTH}:{VIDEO_HEIGHT}:"
                "force_original_aspect_ratio=decrease,"
                f"pad={VIDEO_WIDTH}:{VIDEO_HEIGHT}:(ow-iw)/2:(oh-ih)/2,"
                "fps=24"
            ),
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

    def extract_audio(self, path: str) -> Optional[str]:
        if not self.ffmpeg_path:
            raise RuntimeError("ffmpeg is unavailable")
        if not path or not os.path.isfile(path):
            raise FileNotFoundError(path)

        descriptor, audio_path = tempfile.mkstemp(
            prefix="yep-video-audio-",
            suffix=".mp3",
        )
        os.close(descriptor)
        command = [
            self.ffmpeg_path,
            "-hide_banner",
            "-loglevel",
            "error",
            "-nostdin",
            "-y",
            "-i",
            path,
            "-map",
            "0:a:0",
            "-vn",
            "-codec:a",
            "libmp3lame",
            "-q:a",
            "4",
            audio_path,
        ]
        try:
            result = subprocess.run(
                command,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                check=False,
            )
        except OSError:
            if os.path.exists(audio_path):
                os.remove(audio_path)
            raise
        if result.returncode:
            error = result.stderr.decode("utf-8", errors="replace").strip()
            if "matches no streams" in error.lower():
                os.remove(audio_path)
                return None
            os.remove(audio_path)
            raise RuntimeError(error or "Could not extract audio from video")
        if not os.path.isfile(audio_path) or os.path.getsize(audio_path) == 0:
            if os.path.exists(audio_path):
                os.remove(audio_path)
            return None
        return audio_path

    def stop(self, process) -> None:
        if process and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
