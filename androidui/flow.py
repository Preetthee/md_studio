"""Pure-logic support for the Android (Kivy) UI — no UI imports.

Phase F keeps the Android port honest to the desktop architecture: everything
the Kivy app does beyond drawing widgets goes through this module, which in
turn reuses the same core logic the desktop UI uses — core.scanner for folder
scanning, the engine batch-read contract for embedded dates, and core.metadata
for mismatch comparison. The Kivy layer (androidui/app.py) stays thin on
purpose and is testable only on a device; this module runs anywhere.

The helpers here also back the mobile-UX layer: folder filtering/search,
quick-access shortcuts, recent folders, backup scanning for the restore
flow, and display formatting (sizes, thumbnails).
"""

import os
from dataclasses import dataclass, field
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

# Common Android shared-storage folders offered as one-tap shortcuts on the
# folder picker. Only ones that actually exist are shown (see quick_access).
QUICK_FOLDER_NAMES = ("DCIM", "Pictures", "Movies", "Download",
                      "Documents", "Screenshots")

# Short ASCII kind labels drawn in the media tile. Kivy's bundled Roboto
# font has no emoji/symbol glyphs, so emoji icons rendered as tofu boxes on
# Android; plain letters work everywhere.
_MEDIA_BADGES = {"image": "IMG", "video": "VID", "other": "FILE"}


# --- folder navigation ---------------------------------------------------------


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


def quick_access(root):
    """Return [(name, path)] for the standard storage folders that exist.

    `root` is the primary shared-storage directory. Missing or unreadable
    shortcuts are skipped silently.
    """
    result = []
    for name in QUICK_FOLDER_NAMES:
        candidate = Path(root) / name
        try:
            if candidate.is_dir():
                result.append((name, str(candidate)))
        except OSError:
            continue
    return result


def remember_folder(recent, path, limit=6):
    """Return a new recent-folders list with `path` moved to the front.

    Pure list arithmetic — the caller persists the result. Duplicates are
    removed case-insensitively; `recent` is never mutated.
    """
    target = str(path)
    kept = [item for item in recent
            if str(item).lower() != target.lower() and Path(item).is_dir()]
    return [target] + kept[:limit - 1]


# --- file rows -----------------------------------------------------------------


@dataclass
class FileRow:
    """One file in the Android file list.

    `file_info` is a core.scanner.FileInfo. `embedded_date` is the best
    available embedded timestamp string (None when the file carries none).
    `mismatch` is True when an embedded date disagrees with the filesystem
    modify date, False when one agrees, None when nothing is comparable.
    `fields`/`comparison` carry the full per-tag detail for the file detail
    popup (comparison entries mirror core.metadata.compare_timestamps).
    `selected` drives the batch and defaults to True.
    """

    file_info: object
    embedded_date: "str | None" = None
    mismatch: "bool | None" = None
    selected: bool = True
    fields: dict = field(default_factory=dict)
    comparison: dict = field(default_factory=dict)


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
        row.fields = timestamps
        row.embedded_date = next(
            (timestamps[f] for f in _DISPLAY_ORDER if timestamps.get(f)),
            None,
        )
        comparison = compare_timestamps(row.file_info, timestamps)
        row.comparison = comparison
        flags = [entry["matches_file_modified"] for entry in comparison.values()]
        if any(flag is False for flag in flags):
            row.mismatch = True
        elif any(flag is True for flag in flags):
            row.mismatch = False
        else:
            row.mismatch = None

    return rows


# --- list filtering -------------------------------------------------------------


def filter_rows(rows, query="", mode="all"):
    """Return the rows matching a search query and a mismatch filter mode.

    `mode` is "all", "mismatched" (embedded date disagrees), "matched"
    (an embedded date agrees with the filesystem), or "nodate" (nothing
    comparable). Rows keep their selection state; filtering only chooses
    which rows the list shows. Selection changes apply to the full row set.
    """
    needle = query.strip().lower()
    kept = []
    for row in rows:
        if mode == "mismatched" and row.mismatch is not True:
            continue
        if mode == "matched" and row.mismatch is not False:
            continue
        if mode == "nodate" and row.mismatch is not None:
            continue
        if needle and needle not in row.file_info.name.lower():
            continue
        kept.append(row)
    return kept


# --- display helpers -----------------------------------------------------------


def format_size(size_bytes: int) -> str:
    """Human-readable file size ("1.4 MB") for row details."""
    value = float(size_bytes)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            if unit == "B":
                return f"{int(value)} {unit}"
            return f"{value:.1f} {unit}"
        value /= 1024
    return f"{size_bytes} B"  # unreachable; keeps the linter honest


def media_badge(kind: str) -> str:
    """ASCII tile label for a media kind ("IMG", "VID" or "FILE")."""
    return _MEDIA_BADGES.get(kind, _MEDIA_BADGES["other"])


# --- history display ------------------------------------------------------------


def history_job_display(job: dict) -> dict:
    """Display strings for one stored processing-history job card.

    Mirrors the desktop History page (ui/history_panel.py): title with the
    finish time and state, "source -> destinations" (just the source for
    restore jobs, which have no destinations), counts plus elapsed seconds,
    and up to five file names ("(+N more)" beyond that). Tolerates partial
    or malformed records in older/newer history files.
    """
    counts = job.get("counts")
    if not isinstance(counts, dict):
        counts = {}
    raw_destinations = job.get("destinations")
    if not isinstance(raw_destinations, list):
        raw_destinations = []
    destinations = [str(item) for item in raw_destinations if str(item)]
    source = str(job.get("source_tag", "?"))
    # ASCII arrow: Roboto in the APK has no U+2192 glyph (it rendered as tofu).
    route = (f"{source} -> {', '.join(destinations)}"
             if destinations else source)
    cancelled = bool(job.get("cancelled"))
    state = "Cancelled" if cancelled else "Finished"
    totals = (
        f"{counts.get('completed', 0)} completed \u00b7 "
        f"{counts.get('failed', 0)} failed \u00b7 "
        f"{counts.get('skipped', 0)} skipped \u00b7 "
        f"{job.get('elapsed', 0)}s"
    )
    raw_files = job.get("files")
    if not isinstance(raw_files, list):
        raw_files = []
    names = [str(name) for name in raw_files[:5]]
    files = ", ".join(names)
    if len(raw_files) > 5:
        files += f" (+{len(raw_files) - 5} more)"
    return {
        "title": f"{job.get('finished', '?')}  \u2014  {state}",
        "state": state,
        "cancelled": cancelled,
        "route": route,
        "totals": totals,
        "files": files,
    }


def backup_directories(path, recursive=False) -> list:
    """Directories to search for .bak siblings, for the restore flow.

    Non-recursive returns just `path`; recursive collects every subfolder
    via os.walk (unreadable directories are skipped silently). find_backups
    ignores directories without usable backups, so over-broad lists are fine.
    """
    directories = [str(path)]
    if recursive:
        root = Path(path)
        for current, dirnames, _filenames in os.walk(root):
            for name in dirnames:
                directories.append(str(Path(current) / name))
    return directories


def selected_file_paths(rows) -> list:
    """Paths of the selected rows, in list order."""
    return [row.file_info.path for row in rows if row.selected]