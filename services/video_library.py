import os
import shutil
from dataclasses import dataclass
from typing import List, Protocol, Tuple


VIDEO_EXTENSIONS = (
    ".mp4",
    ".mov",
    ".mkv",
    ".avi",
    ".m4v",
    ".webm",
    ".wmv",
    ".mpeg",
    ".mpg",
)


@dataclass(frozen=True)
class VideoImportFailure:
    filename: str
    error: OSError


@dataclass
class VideoImportResult:
    imported_paths: List[str]
    failures: List[VideoImportFailure]


class VideoLibraryPort(Protocol):
    def fingerprint(self) -> Tuple[Tuple[str, int, int], ...]: ...

    def list_videos(self) -> List[str]: ...

    def import_files(self, paths: List[str]) -> VideoImportResult: ...


class VideoLibrary:
    def __init__(self, video_root: str):
        self.video_root = video_root

    def fingerprint(self) -> Tuple[Tuple[str, int, int], ...]:
        """Return deterministic file metadata without opening video content."""
        os.makedirs(self.video_root, exist_ok=True)
        entries = []
        for root, directories, filenames in os.walk(self.video_root):
            directories.sort(key=str.casefold)
            for filename in sorted(filenames, key=str.casefold):
                if not filename.casefold().endswith(VIDEO_EXTENSIONS):
                    continue
                path = os.path.join(root, filename)
                try:
                    stat = os.stat(path)
                except OSError:
                    continue
                if not os.path.isfile(path):
                    continue
                entries.append(
                    (
                        os.path.relpath(path, self.video_root).replace(os.sep, "/"),
                        stat.st_mtime_ns,
                        stat.st_size,
                    )
                )
        return tuple(entries)

    def list_videos(self) -> List[str]:
        os.makedirs(self.video_root, exist_ok=True)
        paths = []
        for root, directories, filenames in os.walk(self.video_root):
            directories.sort(key=str.casefold)
            for filename in filenames:
                path = os.path.join(root, filename)
                if (
                    filename.casefold().endswith(VIDEO_EXTENSIONS)
                    and os.path.isfile(path)
                ):
                    paths.append(path)
        return sorted(
            paths,
            key=lambda path: os.path.relpath(path, self.video_root).casefold(),
        )

    def import_files(self, paths: List[str]) -> VideoImportResult:
        os.makedirs(self.video_root, exist_ok=True)
        imported_paths = []
        failures = []

        for path in paths:
            source = os.path.abspath(path)
            destination = os.path.join(self.video_root, os.path.basename(source))
            if os.path.normcase(source) != os.path.normcase(destination):
                stem, extension = os.path.splitext(destination)
                suffix = 2
                while os.path.exists(destination):
                    destination = f"{stem} ({suffix}){extension}"
                    suffix += 1
                try:
                    shutil.copy2(source, destination)
                except OSError as error:
                    failures.append(
                        VideoImportFailure(os.path.basename(source), error)
                    )
                    continue
            imported_paths.append(destination)

        return VideoImportResult(imported_paths, failures)
