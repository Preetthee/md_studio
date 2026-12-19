"""Filesystem scanning: find media files and gather basic file information.

Pure logic only — no UI imports. Everything the File Explorer page needs
comes from this module.
"""

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from config import SUPPORTED_EXTENSIONS, kind_for_extension


@dataclass(frozen=True)
class FileInfo:
    """Basic facts about a media file, gathered from the filesystem.

    `file_modify_date` is a filesystem timestamp, not an embedded metadata
    tag; keep that distinction in mind when comparing.
    """

    path: Path
    name: str
    size_bytes: int
    file_modify_date: datetime
    extension: str
    kind: str  # "image", "video", or "other"


def filter_media_files(paths) -> list[Path]:
    """Keep only paths whose extension is a supported media type."""
    return [path for path in paths if Path(path).suffix.lower() in SUPPORTED_EXTENSIONS]


def get_file_information(path) -> "FileInfo | None":
    """Build a FileInfo for a single path, or None when it cannot be read."""
    path = Path(path)
    try:
        stat = path.stat()
    except OSError:
        return None
    return FileInfo(
        path=path,
        name=path.name,
        size_bytes=stat.st_size,
        file_modify_date=datetime.fromtimestamp(stat.st_mtime),
        extension=path.suffix.lower(),
        kind=kind_for_extension(path.suffix),
    )


def scan_directory(path, recursive: bool = False) -> list[FileInfo]:
    """Scan a folder and return FileInfo objects for supported media files.

    Unreadable entries are skipped rather than raising. Results are sorted
    by file name (case-insensitive). With `recursive=True`, subfolders are
    scanned as well.
    """
    root = Path(path)
    if not root.is_dir():
        return []

    candidates = root.rglob("*") if recursive else root.iterdir()

    results: list[FileInfo] = []
    for candidate in candidates:
        try:
            if not candidate.is_file():
                continue
            if candidate.suffix.lower() not in SUPPORTED_EXTENSIONS:
                continue
            info = get_file_information(candidate)
        except OSError:
            continue
        if info is not None:
            results.append(info)

    results.sort(key=lambda item: item.name.lower())
    return results