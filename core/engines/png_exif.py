"""PNG date support for the built-in engine (Phase G).

Pure-Python reading and writing of the three ExifTool date tags in PNG
files, with no dependencies. The payload-agnostic TIFF machinery lives in
core.engines.tiff_core (shared with the JPEG and HEIC engines); this
module keeps the PNG-specific parts: chunk walking, the tIME/tEXt/eXIf
chunk formats, and the container-level write policy.

Routing mirrors ExifTool 13.64's PNG.pm/WritePNG.pl behaviour, verified by
probes 1-7 (see HANDOFF §3):

- ModifyDate     -> ``tIME`` chunk (7 bytes: year/month/day/hour/min/sec).
- CreateDate     -> ``tEXt`` chunk, keyword ``create-date``, ISO-8601 value
                    with the local offset (e.g. ``2026-12-22T23:36:36+06:00``).
- DateTimeOriginal -> ``eXIf`` chunk whose payload is the raw TIFF (no
                    ``Exif\\0\\0`` prefix; a prefix on an existing chunk is
                    tolerated and stripped, like ExifTool does).

Write policy:

- Existing target chunks are replaced in place (same chunk position; an
  eXIf chunk that can take the value in place keeps its exact size via
  tiff_core's patch path, otherwise its TIFF is rebuilt).
- Missing chunks are inserted before the first data chunk (IDAT/JDAT/JDAA),
  the same insertion point PNG.pm uses; with no data chunk, before IEND.
- The compressed image payload (IDAT bytes) is never re-encoded — only
  copied — so picture bytes stay identical.

Read priority mirrors ExifTool: ``tIME`` wins over the eXIf IFD0
ModifyDate, and the ``tEXt`` create-date wins over the eXIf CreateDate.
eXIf-only values are reported normally. MediaCreateDate has no home in PNG
(capabilities.py drops it before the engine is reached).

Pure logic only — no UI imports.
"""

import struct
import zlib
from datetime import datetime, timezone
from pathlib import Path

from core.engines.tiff_core import (
    DATE_TAGS as _TIFF_DATE_TAGS,
    _as_naive, _parse_tiff, _serialize_tiff, build_minimal_tiff,
    classify_targets, read_tiff_dates,
)

PNG_MAGIC = b"\x89PNG\r\n\x1a\n"

# Canonical tag -> the chunk that carries it, mirroring ExifTool's routing.
DATE_TAGS = {
    "ModifyDate": "tIME",
    "CreateDate": "tEXt",
    "DateTimeOriginal": "eXIf",
}

# tEXt keyword holding the creation date.
_CREATE_KEYWORD = b"create-date"

# Chunk types PNG.pm treats as the picture payload; new metadata chunks go
# before the first of these (or before IEND when there is none).
_DAT_CHUNKS = frozenset({b"IDAT", b"JDAT", b"JDAA"})

# eXIf chunks may legally start with this prefix; PNG.pm writes raw TIFF.
_EXIF_PREFIX = b"Exif\x00\x00"

# Date formats accepted when reading the tEXt create-date value.
_TEXT_DATE_FORMATS = (
    "%Y-%m-%dT%H:%M:%S%z",   # ExifTool-style, with offset (or Z)
    "%Y-%m-%dT%H:%M:%S",     # plain local wall clock
    "%Y-%m-%d %H:%M:%S",     # space-separated fallback
)

_OUT_FORMAT = "%Y:%m:%d %H:%M:%S"


def _chunk_crc(ctype: bytes, payload: bytes) -> bytes:
    """CRC32 over type+payload, the chunk CRC PNG defines."""
    return struct.pack(">I", zlib.crc32(ctype + payload) & 0xFFFFFFFF)


def _walk_chunks(data: bytes):
    """Return [(ctype, payload_start, payload_end)] for the chunk list.

    Stops after IEND. None when the file is not a PNG or a chunk header
    runs past the end of the data. Only headers are inspected; payloads
    (including the whole IDAT stream) are never decoded here.
    """
    if not data.startswith(PNG_MAGIC):
        return None
    chunks = []
    pos = len(PNG_MAGIC)
    n = len(data)
    while pos + 8 <= n:
        length = struct.unpack_from(">I", data, pos)[0]
        ctype = data[pos + 4:pos + 8]
        payload_start = pos + 8
        payload_end = payload_start + length
        if payload_end + 4 > n:
            return None
        chunks.append((ctype, payload_start, payload_end))
        pos = payload_end + 4
        if ctype == b"IEND":
            break
    return chunks


def _strip_exif_prefix(payload: bytes) -> bytes:
    """Drop a leading ``Exif\\0\\0`` if present (ExifTool strips it too)."""
    if payload.startswith(_EXIF_PREFIX):
        return payload[len(_EXIF_PREFIX):]
    return payload


def _parse_text_date(text: str):
    """Parse a tEXt create-date value; None when unparseable."""
    for fmt in _TEXT_DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


def read_png_dates(path) -> dict:
    """Return {tag: value} for the date tags present; {} on failure.

    Values are wall-clock strings ("YYYY:MM:DD HH:MM:SS"). tIME beats the
    eXIf ModifyDate and the tEXt create-date beats the eXIf CreateDate,
    matching ExifTool's read priority; eXIf-only values pass through.
    """
    path = Path(path)
    try:
        data = path.read_bytes()
    except OSError:
        return {}
    chunks = _walk_chunks(data)
    if chunks is None:
        return {}

    meta: dict = {}

    # Baseline: whatever the eXIf chunk carries (only when one exists).
    for ctype, start, end in chunks:
        if ctype == b"eXIf":
            meta.update(read_tiff_dates(_strip_exif_prefix(data[start:end])))

    # tIME wins over the eXIf ModifyDate; with several tIME chunks the last
    # one wins, matching ExifTool's chunk-walk semantics.
    for ctype, start, end in chunks:
        if ctype != b"tIME":
            continue
        payload = data[start:end]
        if len(payload) != 7:
            continue
        year, month, day, hour, minute, second = struct.unpack(
            ">HBBBBB", payload)
        try:
            value = datetime(year, month, day, hour, minute, second)
        except ValueError:
            continue
        meta["ModifyDate"] = value.strftime(_OUT_FORMAT)

    # tEXt create-date wins over the eXIf CreateDate (last chunk wins).
    for ctype, start, end in chunks:
        if ctype != b"tEXt":
            continue
        parts = data[start:end].split(b"\x00", 1)
        if len(parts) != 2 or parts[0] != _CREATE_KEYWORD:
            continue
        parsed = _parse_text_date(parts[1].decode("utf-8", "replace").strip())
        if parsed is not None:
            meta["CreateDate"] = parsed.replace(tzinfo=None).strftime(
                _OUT_FORMAT)

    return meta


def _build_time_payload(dt: datetime) -> bytes:
    """tIME payload: year/month/day/hour/minute/second, big-endian."""
    value = _as_naive(dt)
    return struct.pack(">HBBBBB", value.year, value.month, value.day,
                       value.hour, value.minute, value.second)


def _build_text_payload(dt: datetime) -> bytes:
    """tEXt payload: ``create-date\\0`` + ISO-8601 with the local offset."""
    aware = dt if dt.tzinfo is not None else dt.astimezone()
    text = aware.strftime("%Y-%m-%dT%H:%M:%S%z")
    return _CREATE_KEYWORD + b"\x00" + text.encode("ascii")


def _build_exif_payload(existing: "bytes | None", resolved: list):
    """New eXIf payload carrying the resolved (tag, 19-byte value) pairs.

    When the existing TIFF can take every value in place, it is patched
    byte-for-byte (same size, like ExifTool's in-place patch); otherwise
    the TIFF is rebuilt. `existing` may be None (no eXIf chunk yet), in
    which case a minimal TIFF is created. Returns (payload, error-or-None).
    """
    if existing is None:
        updates = {}
        for tag, value in resolved:
            ifd_key, tag_no = _TIFF_DATE_TAGS[tag]
            updates[(ifd_key, tag_no)] = value + b"\x00"
        return build_minimal_tiff(updates), None

    parsed = _parse_tiff(existing)
    if parsed is None:
        return None, "eXIf"
    _patches, updates, all_patchable = classify_targets(parsed, resolved)
    if all_patchable:
        out = bytearray(existing)
        for off, value in _patches:
            out[off:off + len(value)] = value
        return bytes(out), None
    return _serialize_tiff(parsed, updates), None


def write_png_dates(path, targets: list) -> list:
    """Apply (tag, datetime) pairs to one PNG; returns error strings.

    Rebuilds the container around the chunk list: target chunks are
    replaced in place, missing ones are inserted before the first data
    chunk, and IDAT payloads are copied untouched. The caller restores the
    file mtime (-P semantics) — this function only touches content.
    """
    path = Path(path)
    for tag, _dt in targets:
        if tag not in DATE_TAGS:
            return [f"Error: Unknown tag '{tag}' ({path.name})"]

    try:
        data = path.read_bytes()
    except OSError as error:
        return [f"Error: {error} ({path.name})"]

    chunks = _walk_chunks(data)
    if chunks is None:
        return [f"Error: Not a valid PNG ({path.name})"]

    # Resolve the requested values into chunk payloads.
    time_payload = None
    text_payload = None
    exif_payload = None
    exif_error = None
    for tag, dt in targets:
        if tag == "ModifyDate":
            time_payload = _build_time_payload(dt)
        elif tag == "CreateDate":
            text_payload = _build_text_payload(dt)
        elif tag == "DateTimeOriginal":
            value = _as_naive(dt).strftime("%Y:%m:%d %H:%M:%S").encode("ascii")
            existing = None
            for ctype, start, end in chunks:
                if ctype == b"eXIf":
                    existing = _strip_exif_prefix(data[start:end])
                    break
            exif_payload, exif_error = _build_exif_payload(existing,
                                                           [("DateTimeOriginal",
                                                             value)])
    if exif_error is not None:
        return [f"Error: Cannot parse the eXIf chunk ({path.name})"]

    # Insertion point: before the first data chunk, else before IEND,
    # else after the last chunk.
    insert_at = len(chunks)
    for index, (ctype, _start, _end) in enumerate(chunks):
        if ctype in _DAT_CHUNKS or ctype == b"IEND":
            insert_at = index
            break

    def chunk(ctype: bytes, payload: bytes) -> bytes:
        return (struct.pack(">I", len(payload)) + ctype + payload
                + _chunk_crc(ctype, payload))

    # New chunks only for types the file does not already carry; existing
    # ones are replaced in place by the loop below. A tEXt chunk with a
    # different keyword does not count as the create-date chunk.
    present = {ctype for ctype, _start, _end in chunks}
    has_create_text = any(
        ctype == b"tEXt"
        and data[start:end].split(b"\x00", 1)[:1] == [_CREATE_KEYWORD]
        for ctype, start, end in chunks)
    new_chunks = []
    if exif_payload is not None and b"eXIf" not in present:
        new_chunks.append(chunk(b"eXIf", exif_payload))
    if text_payload is not None and not has_create_text:
        new_chunks.append(chunk(b"tEXt", text_payload))
    if time_payload is not None and b"tIME" not in present:
        new_chunks.append(chunk(b"tIME", time_payload))

    # Replace existing target chunks in place; insert the rest at the
    # insertion point; copy everything else byte-for-byte.
    replaced = {"tIME": False, "tEXt": False, "eXIf": False}
    out = bytearray(data[:len(PNG_MAGIC)])
    inserted = False
    for ctype, start, end in chunks:
        if not inserted and (ctype in _DAT_CHUNKS or ctype == b"IEND"):
            out += b"".join(new_chunks)
            inserted = True
        if (ctype == b"tIME" and time_payload is not None
                and not replaced["tIME"]):
            out += chunk(b"tIME", time_payload)
            replaced["tIME"] = True
        elif (ctype == b"tEXt" and text_payload is not None
              and not replaced["tEXt"]
              and data[start:end].split(b"\x00", 1)[:1] == [_CREATE_KEYWORD]):
            out += chunk(b"tEXt", text_payload)
            replaced["tEXt"] = True
        elif (ctype == b"eXIf" and exif_payload is not None
              and not replaced["eXIf"]):
            out += chunk(b"eXIf", exif_payload)
            replaced["eXIf"] = True
        else:
            out += data[start - 8:end + 4]  # length+type+payload+CRC as-is

    if not inserted:
        out += b"".join(new_chunks)

    try:
        path.write_bytes(bytes(out))
    except OSError as error:
        return [f"Error: {error} ({path.name})"]
    return []