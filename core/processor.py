"""Build and validate metadata modification plans; execute batches (M5 + M6).

Pure logic only — no UI imports. Plans describe old -> new values for each
destination tag *without touching the file*; BatchProcessor applies them on
a worker thread and reports progress through a queue.Queue so the UI stays
responsive. Pause and cancel are only honoured at file boundaries, so a
cancelled run never leaves a file mid-write. The engine is injected through
the core.engines.MetadataEngine contract (Phase A), and — when the
backup_before_write setting is on — a one-time .bak copy is made before the
first modification of each file.
"""

import os
import queue
import shutil
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from core.capabilities import format_label, writable_timestamp_tags
from core.metadata import (
    format_utc_offset, get_timestamp_fields, offset_text_for_datetime,
    read_metadata,
)

# Per-file outcome statuses.
COMPLETED = "completed"
FAILED = "failed"
SKIPPED = "skipped"

# Source option representing the filesystem timestamp instead of an
# embedded tag. ExifTool accepts "-FileModifyDate<Tag" natively.
FILE_MODIFY_SOURCE = "FileModifyDate (filesystem)"

# Same idea for the file creation time (st_birthtime/st_ctime). ExifTool
# accepts "-Tag<FileCreateDate" natively; the Python engine resolves it
# the same way (see python_engine._apply_to_file).
FILE_CREATE_SOURCE = "FileCreateDate (filesystem)"

# Maps UI source labels to the bare exiftool tag names they imply.
_SOURCE_TAG_NAMES = {
    FILE_MODIFY_SOURCE: "FileModifyDate",
    FILE_CREATE_SOURCE: "FileCreateDate",
}


def _exiftool_tag(source_tag: str) -> str:
    """Translate a UI source label into the exiftool tag name."""
    return _SOURCE_TAG_NAMES.get(source_tag, source_tag)

# How exiftool formats filesystem-style dates in copy operations.
_EXIFTOOL_DATE_FORMAT = "%Y:%m:%d %H:%M:%S"


@dataclass(frozen=True)
class PlannedChange:
    """One intended old -> new write for a single tag."""

    tag: str
    old_value: "str | None"
    new_value: "str | None"

    @property
    def changes_value(self) -> bool:
        return not _values_equivalent(self.old_value, self.new_value)


_DATE_FORMATS = ("%Y:%m:%d %H:%M:%S%z", "%Y:%m:%d %H:%M:%S")


def _parse_date(value: str):
    """Parse an exiftool-style date string, or None."""
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(value, fmt)
        except ValueError:
            continue
    return None


def _values_equivalent(old: "str | None", new: "str | None") -> bool:
    """True when old and new denote the same instant (or same wall clock).

    ExifTool rounds sub-second timestamps while filesystem stat truncates
    them, so two representations of the same moment can differ by a second.
    Date-like values are compared as instants with 1s tolerance; anything
    unparseable falls back to string equality.
    """
    if old == new:
        return True
    if old is None or new is None:
        return False
    old_dt = _parse_date(old)
    new_dt = _parse_date(new)
    if old_dt is None or new_dt is None:
        return False
    old_naive = old_dt.replace(tzinfo=None)
    new_naive = new_dt.replace(tzinfo=None)
    return abs((old_naive - new_naive).total_seconds()) <= 1


@dataclass
class FilePlan:
    """All intended changes for one file, plus any validation issues."""

    path: Path
    source_tag: str
    changes: list[PlannedChange] = field(default_factory=list)
    issues: list[str] = field(default_factory=list)

    @property
    def has_changes(self) -> bool:
        return any(change.changes_value for change in self.changes)


# Date tags that have an EXIF timezone-offset companion (EXIF 2.31).
_OFFSET_FOR_DATE = {
    "DateTimeOriginal": "OffsetTimeOriginal",
    "CreateDate": "OffsetTimeDigitized",
    "ModifyDate": "OffsetTime",
}
_EXIF_IMAGE_EXTENSIONS = frozenset({".jpg", ".jpeg", ".heic", ".heif"})
# PNG stores CreateDate/ModifyDate in chunks that carry their own/no
# offset; only the eXIf DateTimeOriginal gets an OffsetTimeOriginal tag.
_PNG_DATE_WITH_OFFSET = "DateTimeOriginal"


def _offset_tag_for(destination: str, extension: str) -> "str | None":
    """Return the EXIF offset tag to sync for a destination, or None."""
    off_tag = _OFFSET_FOR_DATE.get(destination)
    if off_tag is None:
        return None
    if extension in _EXIF_IMAGE_EXTENSIONS:
        return off_tag
    if extension == ".png" and destination == _PNG_DATE_WITH_OFFSET:
        return "OffsetTimeOriginal"
    return None


def _offset_for_source_value(value: "str | None") -> "str | None":
    """Timezone offset text matching a plan's new date value."""
    if not value:
        return None
    parsed = _parse_date(value)
    if parsed is None:
        return None
    if parsed.tzinfo is not None:
        # ExifTool writes the wall-clock part of an aware value to EXIF
        # tags unchanged, so the offset must be the source's own offset.
        return format_utc_offset(parsed.utcoffset())
    return offset_text_for_datetime(parsed)


def _existing_offset_tags(meta) -> set:
    """OffsetTime* tag names actually present in a file's metadata."""
    names = {"OffsetTime", "OffsetTimeOriginal", "OffsetTimeDigitized"}
    found = set()
    if not isinstance(meta, dict):
        return found
    for group, content in meta.items():
        if isinstance(content, dict):
            for tag in content:
                name = str(tag).split(":")[-1]
                if name in names:
                    found.add(name)
        else:
            name = str(group).split(":")[-1]
            if name in names:
                found.add(name)
    return found


def build_exiftool_args(source_tag: str, destinations, path,
                        source_value: "str | None" = None,
                        existing_offset_tags=None) -> list[str]:
    """Build the exiftool arguments that would apply this plan.

    ExifTool copy syntax is ``-DESTINATION<SOURCE``: the tag on the left
    receives the value of the tag on the right. So copying the filesystem
    timestamp into CreateDate is ``-CreateDate<FileModifyDate``.

    When `source_value` and `existing_offset_tags` are given, EXIF date
    writes also sync any already-present OffsetTime* tag to the timezone
    offset matching that value. Without this a fixed date keeps a stale
    camera offset, making apps that honour the offset (Google Photos, Apple
    Photos) show shifted hours. Offset tags that were not already in the
    file are not created: EXIF 2.31 tags on older ExifVersion data trigger
    validator warnings and old files without offsets do not need them.

    Example: ["-DateTimeOriginal<FileModifyDate", "-overwrite_original",
    "C:/media/clip.mp4"]. Used by the dry-run display and the batch engine.
    """
    src = _exiftool_tag(source_tag)
    args = [f"-{dest}<{src}" for dest in destinations]
    offset_text = _offset_for_source_value(source_value)
    existing = set(existing_offset_tags or ())
    if offset_text and existing:
        extension = Path(path).suffix.lower()
        added = set()
        for dest in destinations:
            off_tag = _offset_tag_for(dest, extension)
            if off_tag and off_tag in existing and off_tag not in added:
                args.append(f"-{off_tag}={offset_text}")
                added.add(off_tag)
    # -overwrite_original: no _original backup files.
    # -P: preserve the file modification time, so processing never drifts
    # the very timestamp we are copying from (and repeat runs are no-ops).
    args += ["-overwrite_original", "-P", str(path)]
    return args


# Filesystem-style sources resolve their value from the file's stat data
# rather than from embedded tags (build_plan).
_FILESYSTEM_SOURCES = (FILE_MODIFY_SOURCE, FILE_CREATE_SOURCE)


def _filesystem_source_value(file_info, source_tag: str) -> str:
    """Format the filesystem timestamp a source label denotes."""
    if source_tag == FILE_CREATE_SOURCE:
        return file_info.file_create_date.strftime(_EXIFTOOL_DATE_FORMAT)
    return file_info.file_modify_date.strftime(_EXIFTOOL_DATE_FORMAT)


def build_plan(file_info, timestamps: dict, source_tag: str, destinations) -> FilePlan:
    """Compute old -> new values for each destination without writing.

    `timestamps` is the normalized embedded-field dict from
    core.metadata.get_timestamp_fields. `source_tag` is a filesystem
    source (FILE_MODIFY_SOURCE / FILE_CREATE_SOURCE) or an embedded
    field name.
    """
    if source_tag in _FILESYSTEM_SOURCES:
        source_value: "str | None" = _filesystem_source_value(file_info,
                                                       source_tag)
    else:
        source_value = timestamps.get(source_tag)

    plan = FilePlan(path=file_info.path, source_tag=source_tag)

    if source_value is None:
        plan.issues.append(f"Source '{source_tag}' has no value in this file.")
    if not destinations:
        plan.issues.append("No destination tags selected.")
    if source_tag in destinations and source_value is not None:
        plan.issues.append(
            f"'{source_tag}' is both source and destination (no-op)."
        )

    for tag in destinations:
        plan.changes.append(
            PlannedChange(
                tag=tag,
                old_value=timestamps.get(tag),
                new_value=source_value,
            )
        )

    return plan


def execute_dry_run(engine, file_info, source_tag: str, destinations) -> FilePlan:
    """Re-read the file from disk and build its plan. Nothing is written.

    Re-reading (instead of reusing cached timestamps) makes the dry run
    reflect the file's true current state.
    """
    timestamps = get_timestamp_fields(read_metadata(engine, file_info.path))
    return build_plan(file_info, timestamps, source_tag, destinations)


# --- batch execution (Milestone 6) ------------------------------------------

# Files per batched metadata pre-read in BatchProcessor.run(). Matching
# ExifToolEngine._READ_BATCH_SIZE keeps one engine call aligned with one
# ExifTool invocation; other engines simply loop internally.
_READ_CHUNK = 25


@dataclass(frozen=True)
class FileResult:
    """Outcome of processing one file inside a batch."""

    path: Path
    name: str
    status: str  # COMPLETED, FAILED, or SKIPPED
    message: str


@dataclass
class BatchJob:
    """Everything needed to process a batch of files."""

    files: list
    source_tag: str
    destinations: list[str]

    def __post_init__(self):
        if not self.destinations:
            raise ValueError("A batch needs at least one destination tag.")


class BatchProcessor:
    """Run a BatchJob on a worker thread and report progress via a queue.

    All control happens at file boundaries: pause stops *between* files,
    cancel stops before the next file starts, so the engine is never
    interrupted mid-write and no file is left in an unknown state.

    Events placed on `events` (dicts, safe for queue transport):
        {"kind": "start", "total": int, "source_tag": str, "destinations": [...]}
        {"kind": "current", "index": int, "name": str}
        {"kind": "file", "index": int, "result": FileResult}
        {"kind": "finished", "summary": dict}
    """

    def __init__(
        self,
        engine,
        job: BatchJob,
        events: "queue.Queue",
        pause_event: "threading.Event | None" = None,
        cancel_event: "threading.Event | None" = None,
        file_timeout: int = 120,
        verify: bool = True,
        backup: bool = True,
    ):
        self.engine = engine
        self.job = job
        self.events = events
        self.pause_event = pause_event or threading.Event()
        self.cancel_event = cancel_event or threading.Event()
        self.file_timeout = file_timeout
        self.verify = verify
        self.backup = backup

    # --- controls -------------------------------------------------------------

    def pause(self):
        """Finish the current file, then wait at the next file boundary."""
        self.pause_event.set()

    def resume(self):
        self.pause_event.clear()

    def cancel(self):
        """Stop before the next file; the in-flight file still completes."""
        self.cancel_event.set()

    # --- execution --------------------------------------------------------------

    def process_file(self, file_info, meta: dict | None = None) -> FileResult:
        """Apply the plan to one file. Never raises; outcome is a FileResult.

        `meta` optionally carries pre-read engine metadata (the batch loop
        reads many files in one engine call); when omitted the file reads
        its own metadata here.
        """

        def result(status, message):
            return FileResult(path=file_info.path, name=file_info.name,
                              status=status, message=message)

        if not self.job.destinations:
            return result(FAILED, "No destination tags selected.")

        # Per-format writability: some containers have no home for a
        # destination tag (e.g. MediaCreateDate in PNG/JPEG), so filter
        # destinations before planning. Verification then only checks
        # what a write can actually deliver, and the result message
        # reports the dropped tags honestly.
        writable = writable_timestamp_tags(file_info.extension)
        destinations = [t for t in self.job.destinations if t in writable]
        unsupported = [t for t in self.job.destinations if t not in writable]
        skipped_note = (
            f" {', '.join(unsupported)} not writable in "
            f"{format_label(file_info.extension)}."
            if unsupported else ""
        )

        if not destinations:
            return result(
                SKIPPED,
                f"No selected destination tag is writable in "
                f"{format_label(file_info.extension)} files.",
            )

        if meta is None:
            meta = read_metadata(self.engine, file_info.path)
        timestamps = get_timestamp_fields(meta)
        plan = build_plan(file_info, timestamps, self.job.source_tag,
                          destinations)

        if any(issue.startswith("Source") for issue in plan.issues):
            return result(SKIPPED, plan.issues[0])

        if not plan.has_changes:
            return result(SKIPPED, "Destinations already match the source.")

        # Backup-before-write (Phase A): one-time .bak copy beside the
        # original, made only when this file will actually be modified.
        if self.backup:
            try:
                self._ensure_backup(file_info.path)
            except OSError as error:
                return result(FAILED, f"Backup copy failed: {error}")

        source_value = plan.changes[0].new_value if plan.changes else None
        args = build_exiftool_args(
            self.job.source_tag, destinations, file_info.path,
            source_value=source_value,
            existing_offset_tags=_existing_offset_tags(meta),
        )
        outcome = self.engine.execute_command(args, timeout=self.file_timeout)
        if outcome.ok:
            count = sum(1 for change in plan.changes if change.changes_value)
            if self.verify:
                # Safety rule: verify changes by reading metadata again.
                from core.verifier import verify_file

                verification = verify_file(self.engine, file_info.path, plan)
                if verification.ok:
                    return result(
                        COMPLETED, f"Applied {count} tag(s), verified.{skipped_note}"
                    )
                bad = ", ".join(f.tag for f in verification.mismatches)
                return result(
                    FAILED,
                    f"Applied {count} tag(s) but verification failed: {bad}."
                    f"{skipped_note}",
                )
            return result(COMPLETED, f"Applied {count} tag(s).{skipped_note}")

        detail = outcome.stderr.strip() or f"ExifTool exited with code {outcome.returncode}."
        return result(FAILED, detail)

    @staticmethod
    def _ensure_backup(path: Path) -> Path:
        """Create the one-time .bak copy for `path`; never overwrite it.

        An existing backup already holds the pre-edit state, so re-running
        the job must not clobber it with partially edited data. copy2
        preserves timestamps; raises OSError when the copy cannot be made
        (e.g. disk full), which the caller reports as a failed file.
        """
        backup = Path(str(path) + ".bak")
        if backup.exists():
            return backup
        shutil.copy2(path, backup)
        return backup

    def run(self) -> dict:
        """Process every file in the job. Returns a summary dict.

        Runs to completion on the calling (worker) thread; the UI observes
        progress through the events queue.
        """
        start = time.perf_counter()
        total = len(self.job.files)
        counts = {COMPLETED: 0, FAILED: 0, SKIPPED: 0}
        cancelled = False
        processed = 0

        self.events.put({
            "kind": "start",
            "total": total,
            "source_tag": self.job.source_tag,
            "destinations": list(self.job.destinations),
        })

        # Pre-read metadata in chunks: one engine call covers up to
        # _READ_CHUNK files instead of one call per file. Cancellation and
        # pause still evaluate per file, between events.
        metas: list = []

        index = 0
        while index < total:
            file_info = self.job.files[index]

            # Cancellation and pause are evaluated only between files.
            if self.cancel_event.is_set():
                cancelled = True
                break

            while self.pause_event.is_set() and not self.cancel_event.is_set():
                time.sleep(0.1)

            if self.cancel_event.is_set():
                cancelled = True
                break

            self.events.put({
                "kind": "current", "index": index, "name": file_info.name,
            })

            if not metas:
                chunk = self.job.files[index:index + _READ_CHUNK]
                metas = list(self.engine.read_metadata_json_many(
                    [item.path for item in chunk]
                ))
                # Contract says one entry per path; tolerate a short list so
                # a misbehaving engine degrades to empty metadata instead
                # of crashing the batch.
                while len(metas) < len(chunk):
                    metas.append({})

            result = self.process_file(file_info, meta=metas.pop(0))
            counts[result.status] += 1
            processed += 1
            self.events.put({"kind": "file", "index": index, "result": result})
            index += 1

        summary = {
            "total": total,
            "processed": processed,
            "counts": counts,
            "cancelled": cancelled,
            "elapsed": round(time.perf_counter() - start, 1),
            "source_tag": self.job.source_tag,
            "destinations": list(self.job.destinations),
            "files": [item.name for item in self.job.files],
        }
        self.events.put({"kind": "finished", "summary": summary})
        return summary


# --- restore-backup support (user-requested) ----------------------------------

_BAK_SUFFIX = ".bak"


def find_backups(directories) -> list:
    """Locate ``X.bak`` siblings of media files in the given directories.

    Returns [(original, backup)] pairs sorted case-insensitively by name,
    de-duplicated across directories. Only backups whose original carries a
    supported media extension are considered, so unrelated .bak files are
    ignored. An unreadable directory contributes nothing rather than
    raising; a missing original is *not* excluded — the restore path handles
    recreating it.
    """
    from config import SUPPORTED_EXTENSIONS

    pairs = []
    seen = set()
    for directory in directories:
        directory = Path(directory)
        try:
            with os.scandir(directory) as entries:
                for entry in entries:
                    try:
                        if not entry.name.lower().endswith(_BAK_SUFFIX):
                            continue
                        if not entry.is_file():
                            continue
                        original = Path(entry.path[:-len(_BAK_SUFFIX)])
                        if original.suffix.lower() not in SUPPORTED_EXTENSIONS:
                            continue
                        key = str(original).lower()
                        if key in seen:
                            continue
                        seen.add(key)
                        pairs.append((original, Path(entry.path)))
                    except OSError:
                        continue
        except OSError:
            continue
    pairs.sort(key=lambda pair: pair[0].name.lower())
    return pairs


def restore_backups(pairs) -> dict:
    """Copy every .bak back over its original; never raises.

    A missing original is recreated from the backup (counted as
    ``recreated``). The backup file itself is left in place so the restore
    can be repeated; the UI asks whether to delete it afterwards.
    """
    result = {"restored": 0, "recreated": 0, "failed": 0, "errors": []}
    for original, backup in pairs:
        missing = not original.exists()
        try:
            shutil.copy2(backup, original)
        except OSError as error:
            result["failed"] += 1
            result["errors"].append(f"{original.name}: {error}")
        else:
            if missing:
                result["recreated"] += 1
            else:
                result["restored"] += 1
    return result