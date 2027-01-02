"""Pure-Python metadata engine (Phase B + D1 + D2 + G): MP4/MOV/M4V, JPEG,
HEIC, PNG.

Hand-rolled ISO-BMFF (QuickTime/MP4) box walker for video, a hand-rolled
JPEG marker/TIFF parser for JPEG images, and a hand-rolled HEIF container
parser for HEIC (core.engines.heic_exif on top of the shared TIFF machinery
in core.engines.tiff_core). Timestamps live in fixed-size header fields
(video) or fixed-size ASCII slots (images), so writes patch bytes in place
and never touch the media payload — a 12 GB clip takes milliseconds, not
minutes, and no external executable is involved at any point. When an
image lacks a target tag entirely, its Exif block is rebuilt instead (see
jpeg_exif and heic_exif for the policy).

Tag mapping pinned empirically against ExifTool 13.64/13.69 on a real
12.7 GB MP4 (2026-12-21):

- ExifTool reports mvhd dates as ``CreateDate``/``ModifyDate`` (QuickTime
  group) and mdhd dates as ``MediaCreateDate``/``MediaModifyDate`` (per
  track). Writing ``CreateDate``/``ModifyDate``/``DateTimeOriginal``
  through ExifTool lands in a created XMP packet and leaves mvhd stale;
  only ``MediaCreateDate`` reaches the container (mdhd).
- This engine writes the container itself: ``CreateDate`` -> mvhd
  creation_time, ``ModifyDate`` -> mvhd modification_time,
  ``MediaCreateDate``/``MediaModifyDate`` -> creation/modification_time of
  every mdhd, ``TrackCreateDate``/``TrackModifyDate`` -> tkhd.
- Stored values are UTC seconds since 1904-01-01. Local wall-clock dates
  are converted to UTC on write and back to local time on read, matching
  ExifTool's ``-api QuickTimeUTC`` behaviour (and Google Photos, which
  interprets QuickTime dates as UTC). Without the conversion a video
  fixed in a non-UTC timezone shows shifted hours in UTC-aware galleries.
- ``DateTimeOriginal`` has no home in the MP4 family; this engine reports
  it as an alias of the movie creation date and writes it to mvhd
  creation_time, keeping verification self-consistent.

Reads return a flat dict keyed by tag name (core.metadata handles that
shape), with ``{}`` for unsupported formats and unreadable files — the
same never-raise contract as every other engine.

Pure logic only — no UI imports.
"""

import os
import struct
from datetime import datetime, timedelta, timezone
from pathlib import Path

from core.engines import heic_exif, jpeg_exif, png_exif
from core.engines.base import ExecResult, MetadataEngine
from core.engines.tiff_core import OFFSET_TAGS

# QuickTime epoch: seconds it sits ahead of the Unix epoch.
_QT_EPOCH = datetime(1904, 1, 1, tzinfo=timezone.utc)

# ExifTool-style timestamp strings, e.g. "2020:01:02 03:04:05".
_DATE_FORMAT = "%Y:%m:%d %H:%M:%S"

# Container extensions this engine handles natively. Everything else gets
# honest {} reads and a clear execute_command error.
_MP4_EXTENSIONS = frozenset({".mp4", ".mov", ".m4v"})
_JPEG_EXTENSIONS = frozenset({".jpg", ".jpeg"})
_HEIC_EXTENSIONS = frozenset({".heic", ".heif"})
_PNG_EXTENSIONS = frozenset({".png"})
SUPPORTED_EXTENSIONS = (_MP4_EXTENSIONS | _JPEG_EXTENSIONS
                        | _HEIC_EXTENSIONS | _PNG_EXTENSIONS)

# Boxes whose fixed-size headers hold timestamps this engine manages.
_DATE_BOXES = frozenset({"mvhd", "tkhd", "mdhd"})

# Container boxes the walker descends into to find the date boxes above.
_CONTAINER_BOXES = frozenset({"moov", "trak", "mdia", "minf"})

# Canonical tag -> (box type, field). DateTimeOriginal aliases the movie
# creation date because the MP4 family has no native home for it.
_TAG_MAP = {
    "CreateDate": ("mvhd", "creation"),
    "ModifyDate": ("mvhd", "modification"),
    "DateTimeOriginal": ("mvhd", "creation"),
    "TrackCreateDate": ("tkhd", "creation"),
    "TrackModifyDate": ("tkhd", "modification"),
    "MediaCreateDate": ("mdhd", "creation"),
    "MediaModifyDate": ("mdhd", "modification"),
}

# Tag names reported by the read path, grouped by the box they come from.
_BOX_TAG_NAMES = {
    "mvhd": ("CreateDate", "ModifyDate"),
    "tkhd": ("TrackCreateDate", "TrackModifyDate"),
    "mdhd": ("MediaCreateDate", "MediaModifyDate"),
}

# Marker ExifTool treats as "no value" in these headers.
_UNKNOWN_MARKER = 0xFFFFFFFFFFFFFFFF


def _unpack_time(raw: bytes, offset: int, width: int):
    """Read a stored time field; None when it means 'no value'."""
    value = int.from_bytes(raw[offset:offset + width], "big")
    if value in (0, _UNKNOWN_MARKER):
        return None
    return value


def _parse_command(args: list):
    """Split execute_command arguments into (files, ops, warnings, preserve).

    ops entries are (dest, source_tag-or-None, literal-value-or-None):
    ``-DEST<SRC`` yields (DEST, SRC, None) and ``-DEST=VALUE`` yields
    (DEST, None, VALUE). Options the engine understands but does not
    need are dropped; anything else is reported as a warning rather
    than silently swallowed.
    """
    files = []
    ops = []
    warnings = []
    preserve = False
    for arg in args:
        if not arg.startswith("-"):
            files.append(arg)
            continue
        body = arg[1:]
        if body == "overwrite_original":
            # In-place patching never creates _original backups anyway.
            continue
        if body == "P":
            preserve = True
            continue
        if body == "recurse":
            # The caller already enumerates files one by one.
            continue
        if "<" in body:
            dest, src = body.split("<", 1)
            ops.append((dest, src, None))
        elif "=" in body:
            dest, value = body.split("=", 1)
            ops.append((dest, None, value))
        else:
            warnings.append(f"Warning: Ignoring unsupported option -{body}")
    return files, ops, warnings, preserve


def _qt_seconds(dt: datetime) -> int:
    """Seconds since 1904-01-01 UTC for a local datetime.

    QuickTime/MP4 date fields are defined as UTC instants, so a naive
    datetime is interpreted as local time and converted to UTC, matching
    ExifTool's ``-api QuickTimeUTC`` behaviour and what Google Photos and
    other UTC-aware galleries expect. Aware datetimes keep their instant.
    Negative results are allowed here and rejected at pack time only when
    the box version cannot hold them.
    """
    if dt.tzinfo is None:
        dt = dt.astimezone()
    utc = dt.astimezone(timezone.utc).replace(tzinfo=None)
    naive_epoch = _QT_EPOCH.replace(tzinfo=None)
    return int((utc - naive_epoch).total_seconds())


def _format_qt(value: int) -> str:
    """Format stored QuickTime UTC seconds as a local ExifTool-style string."""
    stored = _QT_EPOCH + timedelta(seconds=value)
    return stored.astimezone().strftime(_DATE_FORMAT)


def _parse_date(value: str):
    """Parse an ExifTool-style date string, or None."""
    for fmt in ("%Y:%m:%d %H:%M:%S%z", "%Y:%m:%d %H:%M:%S"):
        try:
            return datetime.strptime(value, fmt)
        except ValueError:
            continue
    return None


def _iter_boxes(f, start: int, end: int):
    """Yield (offset, type, length, header_size) for boxes within [start, end).

    Handles 32-bit sizes, the 64-bit extended form (length == 1, whose
    8-byte size sits *after* the type) and open-ended boxes (length == 0,
    meaning "to the parent end"). The file is only touched at box
    headers; huge payloads are skipped with seeks, never read.
    """
    pos = start
    while pos + 8 <= end:
        f.seek(pos)
        header = f.read(8)
        if len(header) < 8:
            return
        length = struct.unpack(">I", header[:4])[0]
        box_type = header[4:8].decode("latin1")
        header_size = 8
        if length == 1:
            extended = f.read(8)
            if len(extended) < 8:
                return
            length = struct.unpack(">Q", extended)[0]
            header_size = 16
        elif length == 0:
            length = end - pos
        yield pos, box_type, length, header_size
        pos += length


def _find_date_boxes(f, size: int) -> list:
    """Locate every mvhd/tkhd/mdhd in the file, in file order.

    Returns [(offset, box_type), ...]. Only header bytes are read; the
    media payload is skipped over by seeking.
    """
    found = []

    def walk(start: int, end: int) -> None:
        for offset, box_type, length, header_size in _iter_boxes(f, start, end):
            if box_type in _DATE_BOXES:
                found.append((offset, box_type))
            elif box_type in _CONTAINER_BOXES and length > header_size:
                walk(offset + header_size, offset + length)

    walk(0, size)
    return found


class PythonEngine(MetadataEngine):
    """Built-in MP4/MOV/JPEG/HEIC metadata engine: pure Python.

    Reads the timestamp fields directly — QuickTime-family boxes for
    video, Exif TIFF blocks for images — and writes them by patching
    fixed-size fields in place. Nothing outside the Python standard
    library is used, and the ExifTool executable is never needed.
    """

    name = "python"
    label = "Python (built-in)"

    def is_available(self) -> bool:
        return True

    def get_version(self) -> str:
        return "1.0"

    def check_for_update(self) -> dict:
        """The built-in engine ships with the app; it has no upstream.

        Reporting "up to date" keeps the header badge honest (green check)
        instead of falling through to "Update check failed", and the UI
        therefore never offers an in-app update for this engine.
        """
        return {
            "local_version": self.get_version(),
            "latest_version": self.get_version(),
            "error": None,
            "up_to_date": True,
        }

    # --- reading -------------------------------------------------------------

    def read_metadata_json(self, path) -> dict:
        """Read timestamps as a flat {tag: value} dict; {} on failure.

        Values are formatted exactly like ExifTool displays them: wall
        clock with no offset suffix (e.g. "2026:12:11 20:45:38"). For MP4
        files a zero or all-ones header value means "not set" and is
        omitted; ``DateTimeOriginal`` is reported as an alias of
        ``CreateDate`` because the container has no native field for it.
        JPEG files yield the Exif date tags actually present; PNG files
        report tIME/tEXt/eXIf values with ExifTool's read priority.
        """
        path = Path(path)
        extension = path.suffix.lower()
        if extension in _JPEG_EXTENSIONS:
            return jpeg_exif.read_jpeg_dates(path)
        if extension in _HEIC_EXTENSIONS:
            return heic_exif.read_heic_dates(path)
        if extension in _PNG_EXTENSIONS:
            return png_exif.read_png_dates(path)
        if extension not in _MP4_EXTENSIONS:
            return {}
        try:
            size = path.stat().st_size
            meta: dict = {}
            with path.open("rb") as f:
                for offset, box_type in _find_date_boxes(f, size):
                    f.seek(offset)
                    # Header (8) + version/flags (4) + both times at the
                    # widest (64-bit) width (16) covers either version.
                    raw = f.read(28)
                    if len(raw) < 28:
                        continue
                    version = raw[8]
                    if version == 1:
                        creation = _unpack_time(raw, 12, 8)
                        modification = _unpack_time(raw, 20, 8)
                    else:
                        creation = _unpack_time(raw, 12, 4)
                        modification = _unpack_time(raw, 16, 4)
                    names = _BOX_TAG_NAMES.get(box_type)
                    if not names:
                        continue
                    for name, value in zip(names, (creation, modification)):
                        # First instance wins, mirroring how the UI layer
                        # collapses multi-track ExifTool output.
                        if value is None or name in meta:
                            continue
                        meta[name] = _format_qt(value)
            if "CreateDate" in meta:
                meta["DateTimeOriginal"] = meta["CreateDate"]
            return meta
        except (OSError, struct.error, ValueError):
            return {}

    # --- writing -------------------------------------------------------------

    def execute_command(self, args: list, timeout: int = 30) -> ExecResult:
        """Apply ExifTool-style arguments natively. Never raises.

        Accepts the same `-DEST<SOURCE` copy syntax the processor builds
        (plus `-DEST=VALUE` assignments), tolerates `-overwrite_original`
        and `-P`, and treats `-P` honestly by restoring the file's
        modification time after an in-place patch. `timeout` is accepted
        for interface parity; in-process patches do not need it.
        """
        files, ops, warnings, preserve = _parse_command(args)
        if not files:
            return ExecResult(returncode=1, stdout="",
                              stderr="No file given.")

        errors: list = []
        for file_arg in files:
            try:
                errors.extend(self._apply_to_file(file_arg, ops, preserve))
            except Exception as error:  # never raise into the UI/batch loop
                errors.append(f"Error: {error} ({file_arg})")

        # ExifTool semantics: warnings alone still exit 0; only real
        # errors fail the run. Both travel on stderr.
        if errors:
            return ExecResult(returncode=1, stdout="",
                              stderr="\n".join(errors + warnings))
        return ExecResult(returncode=0, stdout="",
                          stderr="\n".join(warnings))

    def _apply_to_file(self, file_arg: str, ops: list,
                       preserve: bool) -> list:
        """Resolve every op against one file and patch it; returns errors."""
        path = Path(file_arg)
        extension = path.suffix.lower()
        if extension not in SUPPORTED_EXTENSIONS:
            return [
                f"Error: Unsupported format '{path.suffix}' - the built-in "
                f"engine handles MP4, MOV, M4V, JPEG, HEIC and PNG "
                f"({file_arg})"
            ]
        if not path.exists():
            return [f"Error: No such file - {file_arg}"]

        jpeg = extension in _JPEG_EXTENSIONS
        heic = extension in _HEIC_EXTENSIONS
        png = extension in _PNG_EXTENSIONS
        if jpeg:
            known_tags = jpeg_exif.DATE_TAGS
        elif heic:
            known_tags = heic_exif.DATE_TAGS
        elif png:
            known_tags = png_exif.DATE_TAGS
        else:
            known_tags = _TAG_MAP
        # PNG only carries an EXIF DateTimeOriginal; its CreateDate/modify
        # dates live in tEXt/tIME which encode no separate offset tag.
        if jpeg or heic:
            offset_tags = set(OFFSET_TAGS)
        elif png:
            offset_tags = {"OffsetTimeOriginal"}
        else:
            offset_tags = set()

        try:
            stat_before = path.stat()
            embedded = None  # lazily read once per file
            targets = []
            for dest, src, literal in ops:
                if dest in offset_tags:
                    if literal is None:
                        return [f"Error: Offset tag '{dest}' needs a "
                                f"literal value ({file_arg})"]
                    targets.append((dest, literal.strip()))
                    continue
                if dest not in known_tags:
                    return [f"Error: Unknown tag '{dest}' ({file_arg})"]
                if literal is not None:
                    parsed = _parse_date(literal)
                    if parsed is None:
                        return [f"Error: Cannot parse date '{literal}' "
                                f"for {dest} ({file_arg})"]
                    targets.append((dest, parsed))
                    continue
                if src == "FileModifyDate":
                    value = datetime.fromtimestamp(stat_before.st_mtime)
                elif src == "FileCreateDate":
                    # st_birthtime is the real creation time on macOS; on
                    # other platforms it is absent and st_ctime is the
                    # best available equivalent.
                    created = getattr(stat_before, "st_birthtime",
                                       stat_before.st_ctime)
                    value = datetime.fromtimestamp(created)
                else:
                    if embedded is None:
                        embedded = self.read_metadata_json(path)
                    raw = embedded.get(src)
                    if raw is None:
                        return [f"Error: Source '{src}' has no value in "
                                f"{file_arg}"]
                    parsed = _parse_date(str(raw))
                    if parsed is None:
                        return [f"Error: Cannot parse source value '{raw}' "
                                f"for {src} ({file_arg})"]
                    value = parsed
                targets.append((dest, value))

            if jpeg:
                file_errors = jpeg_exif.write_jpeg_dates(path, targets)
            elif heic:
                file_errors = heic_exif.write_heic_dates(path, targets)
            elif png:
                file_errors = png_exif.write_png_dates(path, targets)
            else:
                file_errors = self._patch(path, targets)

            # -P semantics: an in-place write bumps the file mtime, so
            # restore it to keep repeat runs stable (the processor always
            # passes -P, and the copied timestamp comes from this same
            # filesystem time).
            if preserve and not file_errors:
                os.utime(path, ns=(stat_before.st_atime_ns,
                                   stat_before.st_mtime_ns))
            return file_errors
        except OSError as error:
            return [f"Error: {error} ({file_arg})"]

    def _patch(self, path: Path, targets: list) -> list:
        """Patch mvhd/tkhd/mdhd time fields in place; returns error strings.

        Every box of the mapped type receives the value, so all tracks
        agree after a write. The media payload is never rewritten.
        """
        errors = []
        size = path.stat().st_size
        with path.open("r+b") as f:
            offsets = {}
            for offset, box_type in _find_date_boxes(f, size):
                offsets.setdefault(box_type, []).append(offset)

            for tag, dt in targets:
                box_type, which = _TAG_MAP[tag]
                seconds = _qt_seconds(dt)
                boxes = offsets.get(box_type)
                if not boxes:
                    errors.append(
                        f"Error: {tag}: file has no {box_type} box "
                        f"({path.name})"
                    )
                    continue
                for offset in boxes:
                    f.seek(offset)
                    head = f.read(13)
                    if len(head) < 13:
                        errors.append(f"Error: {tag}: truncated {box_type} "
                                      f"box ({path.name})")
                        continue
                    version = head[8]
                    wide = version == 1
                    field_offset = offset + 12 + (0 if which == "creation"
                                                  else (8 if wide else 4))
                    try:
                        f.seek(field_offset)
                        f.write(struct.pack(">Q" if wide else ">I", seconds))
                    except struct.error:
                        errors.append(
                            f"Error: {tag}: {seconds} does not fit a "
                            f"32-bit time field ({path.name})"
                        )
        return errors