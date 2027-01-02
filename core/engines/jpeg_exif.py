"""JPEG EXIF date support for the built-in engine (Phase D1).

Pure-Python reading and writing of the three ExifTool date tags in JPEG
files, with no dependencies. The payload-agnostic TIFF machinery lives in
core.engines.tiff_core (shared with the HEIC engine, Phase D2); this
module keeps the JPEG-specific parts: APP1 segment discovery and the
container-level write policy.

Writing policy:

- When every target tag already exists with room for the 20-byte value,
  the strings are patched in place: file size unchanged, minimal diff —
  the same philosophy as the MP4 container writes.
- When a tag is missing or its slot is too short, the whole Exif segment
  is rebuilt instead: IFD entries and their data are copied, new entries
  are inserted in sorted position, and every offset is recomputed. When
  the file has no Exif segment at all, a minimal one is created. Either
  way the compressed image payload is never touched.

Known limitation of the rebuild path: sub-IFD pointers at IFD0 level
(Exif 0x8769, GPS 0x8825, Interop 0xA005) and the thumbnail pointer
(0x0201, whose payload is assumed to run to the end of the TIFF) are
relocated correctly; deeper pointer chains inside vendor MakerNotes are
copied byte-for-byte and keep their original relative offsets.

Values are written as wall-clock strings with no timezone offset, matching
how this engine treats every other format. The matching ExifIFD offset tags
(OffsetTimeOriginal etc.) are updated in the same write so the stored
timezone stays consistent with the rewritten date.

Pure logic only — no UI imports.
"""

import struct
from pathlib import Path

from core.engines.tiff_core import (
    DATE_TAGS, OFFSET_TAGS, _parse_tiff, _serialize_tiff,
    build_minimal_tiff, build_updates, classify_targets,
    existing_offset_tags, read_tiff_dates, resolve_target_values,
)


def _find_exif_app1(data: bytes):
    """Return (tiff_bytes, tiff_file_start) of the Exif APP1, or None.

    Walks JPEG marker segments from just after the SOI; only segment
    headers are inspected, never the compressed scan. `tiff_file_start`
    is the file offset of the TIFF header, so in-place patches can be
    applied with absolute offsets.
    """
    n = len(data)
    pos = 2
    while pos + 1 < n:
        if data[pos] != 0xFF:
            return None
        # Skip any run of fill bytes; the marker code follows them.
        while pos < n and data[pos] == 0xFF:
            pos += 1
        if pos + 1 >= n:
            return None
        marker = data[pos]
        pos += 1
        if (marker == 0x01 or marker == 0xD8 or marker == 0xD9
                or 0xD0 <= marker <= 0xD7):
            continue  # Standalone marker: no length field.
        if pos + 2 > n:
            return None
        length = struct.unpack_from(">H", data, pos)[0]
        pos += 2
        if marker == 0xE1:
            if length >= 8 and data[pos:pos + 6] == b"Exif\x00\x00":
                return data[pos + 6:pos + length - 2], pos + 6
        elif marker == 0xDA:
            return None  # Start of scan: everything after is compressed data.
        if length < 2:
            return None
        pos += length - 2
    return None

def read_jpeg_dates(path) -> dict:
    """Return {tag: value} for the Exif date tags present; {} on failure.

    Values are wall-clock strings ("YYYY:MM:DD HH:MM:SS"), optionally with
    subseconds, matching ExifTool's display. All-zero dates count as unset.
    """
    path = Path(path)
    try:
        data = path.read_bytes()
    except OSError:
        return {}
    found = _find_exif_app1(data)
    if found is None:
        return {}
    tiff, _offset = found
    return read_tiff_dates(tiff)


def write_jpeg_dates(path, targets: list) -> list:
    """Apply (tag, datetime) pairs to one JPEG; returns error strings.

    Never raises for expected failures. When all targets can be patched in
    place the file is edited with r+b (size unchanged); otherwise the Exif
    segment is rebuilt. The caller is responsible for restoring the file
    mtime (-P semantics) — this function only touches content.
    """
    path = Path(path)
    for tag, _dt in targets:
        if tag not in DATE_TAGS and tag not in OFFSET_TAGS:
            return [f"Error: Unknown tag '{tag}' ({path.name})"]

    try:
        data = path.read_bytes()
    except OSError as error:
        return [f"Error: {error} ({path.name})"]

    try:
        found = _find_exif_app1(data)
        if found is None:
            resolved = resolve_target_values(targets)
            return _write_new_segment(path, data, resolved)

        tiff, tiff_start = found
        parsed = _parse_tiff(tiff)
        if parsed is None:
            return [f"Error: Cannot parse the Exif segment ({path.name})"]
        resolved = resolve_target_values(
            targets, existing_offset_tags(parsed))
    except ValueError as error:
        return [f"Error: {error} ({path.name})"]

    # Classify every target: all of them go into `updates` (the rebuilt
    # segment needs every value); `patches` tracks which ones could also
    # be written in place. If every target is patchable, patch in place;
    # otherwise rebuild the whole segment once, covering all targets.
    patches, updates, all_patchable = classify_targets(parsed, resolved)

    try:
        if all_patchable:
            with path.open("r+b") as f:
                for off, value in patches:
                    f.seek(tiff_start + off)
                    f.write(value)
        else:
            new_tiff = _serialize_tiff(parsed, updates)
            segment_length = len(new_tiff) + 8
            if segment_length > 0xFFFF:
                return [f"Error: Exif segment too large to rebuild "
                        f"({path.name})"]
            new_segment = (b"\xff\xe1"
                           + struct.pack(">H", segment_length)
                           + b"Exif\x00\x00" + new_tiff)
            # Replace the old segment: rewrite everything after the SOI.
            segment_start = tiff_start - 10  # FF E1 len(2) "Exif\0\0"(6)
            new_data = data[:segment_start] + new_segment \
                + data[tiff_start + len(tiff):]
            path.write_bytes(new_data)
    except (OSError, struct.error, ValueError, IndexError) as error:
        return [f"Error: {error} ({path.name})"]
    return []

def _write_new_segment(path, data: bytes, resolved: list) -> list:
    """Create a minimal Exif APP1 (no segment existed) and insert it."""
    try:
        new_tiff = build_minimal_tiff(build_updates(resolved))
        segment_length = len(new_tiff) + 8
        if segment_length > 0xFFFF:
            return [f"Error: Exif segment too large to rebuild "
                    f"({path.name})"]
        segment = (b"\xff\xe1"
                   + struct.pack(">H", segment_length)
                   + b"Exif\x00\x00" + new_tiff)
        # Insert right after the SOI; APP1 before any other segment is
        # valid and is what fresh EXIF looks like in most writers.
        path.write_bytes(data[:2] + segment + data[2:])
    except (OSError, struct.error, ValueError, IndexError) as error:
        return [f"Error: {error} ({path.name})"]
    return []