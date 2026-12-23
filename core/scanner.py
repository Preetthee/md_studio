"""Filesystem scanning: find media files and gather basic file information.

Pure logic only — no UI imports. Everything the File Explorer page needs
comes from this module.

Scanning uses os.scandir rather than Path.rglob: the extension filter runs
on directory-entry names before any stat() syscall, and every matched file
takes exactly one stat() (DirEntry caches the result on Windows). That
keeps folders with tens of thousands of entries fast instead of issuing
two syscalls per entry, which used to make folder selection lag.
"""

import os
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from config import SUPPORTED_EXTENSIONS, kind_for_extension


@dataclass(frozen=True)
class FileInfo:
    """Basic facts about a media file, gathered from the filesystem.

    `file_modify_date` and `file_create_date` are filesystem timestamps,
    not embedded metadata tags; keep that distinction in mind when
    comparing. `file_create_date` is st_birthtime where the platform
    provides it (macOS) and st_ctime elsewhere (Windows/Linux), matching
    what the engines resolve for a FileCreateDate source.
    """

    path: Path
    name: str
    size_bytes: int
    file_modify_date: datetime
    file_create_date: datetime
    extension: str
    kind: str  # "image", "video", or "other"


def _creation_time(stat) -> datetime:
    """Filesystem creation time: st_birthtime when present, else st_ctime."""
    created = getattr(stat, "st_birthtime", None)
    if created is None:
        created = stat.st_ctime
    return datetime.fromtimestamp(created)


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
        file_create_date=_creation_time(stat),
        extension=path.suffix.lower(),
        kind=kind_for_extension(path.suffix),
    )


def _make_file_info(name: str, full_path: str, suffix: str, stat) -> "FileInfo | None":
    """Build a FileInfo from a scandir entry's cached stat, or None.

    Anomalous timestamps (negative or out of range) yield None instead of
    raising, so one bad entry never sinks the whole scan.
    """
    try:
        return FileInfo(
            path=Path(full_path),
            name=name,
            size_bytes=stat.st_size,
            file_modify_date=datetime.fromtimestamp(stat.st_mtime),
            file_create_date=_creation_time(stat),
            extension=suffix,
            kind=kind_for_extension(suffix),
        )
    except (OSError, ValueError, OverflowError):
        return None


def scan_directory(path, recursive: bool = False) -> list[FileInfo]:
    """Scan a folder and return FileInfo objects for supported media files.

    Unreadable entries are skipped rather than raising. Results are sorted
    by file name (case-insensitive). With `recursive=True`, subfolders are
    scanned as well. Non-media entries are filtered by name alone, so they
    cost no stat() call.
    """
    root = Path(path)
    if not root.is_dir():
        return []

    results: list[FileInfo] = []
    pending = [str(root)]

    while pending:
        directory = pending.pop()
        try:
            with os.scandir(directory) as entries:
                for entry in entries:
                    try:
                        # Directory check first: recursion must not depend
                        # on a directory carrying a media extension. On
                        # Windows and modern POSIX this is a free attribute
                        # lookup from the directory enumeration, not a
                        # stat() syscall, so the media filter still saves
                        # the expensive stat() for non-media files.
                        if recursive and entry.is_dir(follow_symlinks=False):
                            pending.append(entry.path)
                            continue
                        suffix = os.path.splitext(entry.name)[1].lower()
                        if suffix not in SUPPORTED_EXTENSIONS:
                            continue
                        if not entry.is_file():
                            continue
                        info = _make_file_info(
                            entry.name, entry.path, suffix, entry.stat()
                        )
                        if info is not None:
                            results.append(info)
                    except OSError:
                        continue
        except OSError:
            continue

        if not recursive:
            break

    results.sort(key=lambda item: item.name.lower())
    return results