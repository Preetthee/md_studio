"""Pure-logic support for the Android (Kivy) UI — no UI imports.

Phase F keeps the Android port honest to the desktop architecture: everything
the Kivy app does beyond drawing widgets goes through this module, which in
turn reuses the same core logic the desktop UI uses — core.scanner for folder
scanning, the engine batch-read contract for embedded dates, and
core.metadata for mismatch comparison. The Kivy layer (androidui/app.py)
stays thin on purpose and is testable only on a device; this module runs
anywhere.
"""

import os
from dataclasses import dataclass
from pathlib import Path

from core.metadata import compare_timestamps, get_timestamp_fields
from core.scanner import scan_directory

# Files per engine batch-read, matching core.processor._READ_CHUNK so one
# engine call covers one chunk on every engine.
_READ_CHUNK = 25

# Preferred display order: the first embedded date found is what the row
# shows. Same order the desktop preview emphasises.
_DISPLAY_ORDER = ("DateTimeOriginal", "CreateDate", "ModifyDate",
                  "MediaCreateDate")


def list_subfolders(path):
    """Return [(name, path)] for the immediate subdirectories of `path`.

    Sorted case-insensitively by name. An unreadable or missing directory
    yields an empty list rather than raising, so the folder picker never
    crashes on a bad path.
    """
    entries = []
    try:
        with os.scandir(path) as it:
            for entry in it:
                try:
                    if entry.is_dir(follow_symlinks=False):
                        entries.append((entry.name, entry.path))
                except OSError:
                    continue
    except OSError:
        return []
    entries.sort(key=lambda item: item[0].lower())
    return entries


def parent_folder(path):
    """Return the parent folder of `path`, or None at the filesystem root.

    Pure path arithmetic — no filesystem access, so it works even when the
    parent is not yet granted/readable.
    """
    resolved = Path(path)
    parent = resolved.parent
    if parent == resolved:
        return None
    return parent


@dataclass
class FileRow:
    """One file in the Android file list.

    `file_info` is a core.scanner.FileInfo. `embedded_date` is the best
    available embedded timestamp string (None when the file carries none).
    `mismatch` is True when an embedded date disagrees with the filesystem
    modify date, False when one agrees, None when nothing is comparable.
    `selected` drives the batch and defaults to True.
    """

    file_info: object
    embedded_date: "str | None" = None
    mismatch: "bool | None" = None
    selected: bool = True


def load_folder(path, recursive=False, engine=None) -> "list[FileRow]":
    """Scan `path` and return FileRow objects with embedded dates filled in.

    Metadata is read through the engine's batch contract (chunks of
    _READ_CHUNK paths per call, same shape as BatchProcessor.run). When
    `engine` is None the rows carry no embedded date and every mismatch is
    None — the list still shows filesystem dates.
    """
    file_infos = scan_directory(path, recursive=recursive)
    rows = [FileRow(file_info=info) for info in file_infos]
    if engine is None or not rows:
        return rows

    metas: list = []
    for index, row in enumerate(rows):
        if not metas:
            chunk_paths = [r.file_info.path for r in rows[index:index + _READ_CHUNK]]
            metas = list(engine.read_metadata_json_many(chunk_paths))
            # Contract says one entry per path; tolerate a short list so a
            # misbehaving engine degrades to empty metadata, not a crash.
            while len(metas) < len(chunk_paths):
                metas.append({})

        meta = metas.pop(0)
        timestamps = get_timestamp_fields(meta)
        row.embedded_date = next(
            (timestamps[field] for field in _DISPLAY_ORDER if timestamps.get(field)),
            None,
        )
        comparison = compare_timestamps(row.file_info, timestamps)
        flags = [entry["matches_file_modified"] for entry in comparison.values()]
        if any(flag is False for flag in flags):
            row.mismatch = True
        elif any(flag is True for flag in flags):
            row.mismatch = False
        else:
            row.mismatch = None

    return rows