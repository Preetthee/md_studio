"""JPEG EXIF date support for the built-in engine (Phase D1).

Pure-Python reading and writing of the three ExifTool date tags in JPEG
files, with no dependencies. Tag locations pinned from the ExifTool source
(EXIF.pm) and confirmed empirically with ExifTool 13.64/13.69:

- IFD0    0x0132 -> ModifyDate       ("DateTime" in the EXIF spec)
- ExifIFD 0x9003 -> DateTimeOriginal
- ExifIFD 0x9004 -> CreateDate       ("DateTimeDigitized" in the EXIF spec)

All three are writable ASCII strings ("YYYY:MM:DD HH:MM:SS").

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
how this engine treats every other format. Offset tags (OffsetTimeOriginal
etc.) are left untouched.

Pure logic only — no UI imports.
"""

import re
import struct
from datetime import datetime, timezone
from pathlib import Path

# Canonical tag -> (ifd key, tag number). Ifd key 0 is IFD0; 0x8769 is the
# Exif sub-IFD referenced from IFD0.
DATE_TAGS = {
    "ModifyDate": (0, 0x0132),
    "DateTimeOriginal": (0x8769, 0x9003),
    "CreateDate": (0x8769, 0x9004),
}

_DATE_FORMAT = "%Y:%m:%d %H:%M:%S"
_DATE_RE = re.compile(r"^\d{4}:\d{2}:\d{2} \d{2}:\d{2}")

# IFD0 tags whose value is an offset to a sub-IFD inside the same TIFF.
_SUBIFD_POINTERS = frozenset({0x8769, 0x8825, 0xA005})


def _as_naive(dt: datetime) -> datetime:
    """Aware datetimes become their UTC wall clock; naive ones pass through."""
    if dt.tzinfo is not None:
        return dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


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


def _parse_entries(tiff: bytes, order: str, offset: int):
    """Parse one IFD; returns [(tag, type, count, raw4), ...] or None."""
    if offset < 0 or offset + 2 > len(tiff):
        return None
    count = struct.unpack_from(order + "H", tiff, offset)[0]
    entries = []
    for i in range(count):
        base = offset + 2 + i * 12
        if base + 12 > len(tiff):
            return None
        tag, typ, cnt = struct.unpack_from(order + "HHI", tiff, base)
        entries.append((tag, typ, cnt, tiff[base + 8:base + 12]))
    return entries


def _entry_value(tiff: bytes, order: str, entry) -> bytes:
    """Resolve an entry's data bytes; short values are inline in raw4."""
    _tag, _typ, cnt, raw = entry
    if cnt * 4 <= 4:
        return raw[:cnt * 4]
    off = struct.unpack_from(order + "I", raw, 0)[0]
    return tiff[off:off + cnt]


def _parse_tiff(tiff: bytes):
    """Parse IFD0 and every sub-IFD it points at; None when malformed."""
    if len(tiff) < 8:
        return None
    order = ">" if tiff[:2] == b"MM" else "<"
    if struct.unpack_from(order + "H", tiff, 2)[0] != 42:
        return None
    ifd0_off = struct.unpack_from(order + "I", tiff, 4)[0]
    ifd0 = _parse_entries(tiff, order, ifd0_off)
    if ifd0 is None:
        return None
    subifds = {}
    for tag, _typ, cnt, raw in ifd0:
        if tag in _SUBIFD_POINTERS and cnt == 1:
            off = struct.unpack_from(order + "I", raw, 0)[0]
            entries = _parse_entries(tiff, order, off)
            if entries is not None:
                subifds[tag] = entries
    return {"order": order, "ifd0": ifd0, "subifds": subifds,
            "source": tiff}


def _find_entry(parsed, ifd_key: int, tag: int):
    """Return the entry tuple for a tag in one IFD, or None."""
    entries = parsed["ifd0"] if ifd_key == 0 else parsed["subifds"].get(ifd_key)
    if entries is None:
        return None
    for entry in entries:
        if entry[0] == tag:
            return entry
    return None


# --- reading -----------------------------------------------------------------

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
    parsed = _parse_tiff(tiff)
    if parsed is None:
        return {}

    meta: dict = {}
    for name, (ifd_key, tag) in DATE_TAGS.items():
        entry = _find_entry(parsed, ifd_key, tag)
        if entry is None:
            continue
        value = _entry_value(tiff, parsed["order"], entry)
        text = value.split(b"\x00", 1)[0].decode("latin1", "replace").strip()
        if not _DATE_RE.match(text) or text.startswith("0000"):
            continue
        meta[name] = text[:19]
    return meta


# --- writing -----------------------------------------------------------------

def write_jpeg_dates(path, targets: list) -> list:
    """Apply (tag, datetime) pairs to one JPEG; returns error strings.

    Never raises for expected failures. When all targets can be patched in
    place the file is edited with r+b (size unchanged); otherwise the Exif
    segment is rebuilt. The caller is responsible for restoring the file
    mtime (-P semantics) — this function only touches content.
    """
    path = Path(path)
    for tag, _dt in targets:
        if tag not in DATE_TAGS:
            return [f"Error: Unknown tag '{tag}' ({path.name})"]

    try:
        data = path.read_bytes()
    except OSError as error:
        return [f"Error: {error} ({path.name})"]

    resolved = [(tag, _as_naive(dt).strftime(_DATE_FORMAT).encode("ascii"))
                for tag, dt in targets]

    found = _find_exif_app1(data)
    if found is None:
        return _write_new_segment(path, data, resolved)

    tiff, tiff_start = found
    parsed = _parse_tiff(tiff)
    if parsed is None:
        return [f"Error: Cannot parse the Exif segment ({path.name})"]

    # Classify every target: all of them go into `updates` (the rebuilt
    # segment needs every value); `patches` tracks which ones could also
    # be written in place. If every target is patchable, patch in place;
    # otherwise rebuild the whole segment once, covering all targets.
    patches = []    # (file offset, 20 bytes)
    updates = {}    # (ifd key, tag) -> 20 bytes
    all_patchable = True
    for tag, value in resolved:
        ifd_key, tag_no = DATE_TAGS[tag]
        updates[(ifd_key, tag_no)] = value + b"\x00"
        entry = _find_entry(parsed, ifd_key, tag_no)
        if entry is not None:
            _t, typ, cnt, raw = entry
            if typ == 2 and cnt >= 20:
                # Any ASCII value of 20+ bytes is always stored external,
                # so the offset below is always well-defined.
                off = tiff_start + struct.unpack_from(
                    parsed["order"] + "I", raw, 0)[0]
                patches.append((off, value + b"\x00"))
                continue
        all_patchable = False

    try:
        if all_patchable:
            with path.open("r+b") as f:
                for off, value in patches:
                    f.seek(off)
                    f.write(value)
        else:
            new_tiff = _serialize_tiff(parsed, updates)
            new_segment = (b"\xff\xe1"
                           + struct.pack(">H", len(new_tiff) + 8)
                           + b"Exif\x00\x00" + new_tiff)
            # Replace the old segment: rewrite everything after the SOI.
            segment_start = tiff_start - 10  # FF E1 len(2) "Exif\0\0"(6)
            new_data = data[:segment_start] + new_segment \
                + data[tiff_start + len(tiff):]
            path.write_bytes(new_data)
    except OSError as error:
        return [f"Error: {error} ({path.name})"]
    return []


def _write_new_segment(path, data: bytes, resolved: list) -> list:
    """Create a minimal Exif APP1 (no segment existed) and insert it."""
    updates = {}
    for tag, value in resolved:
        ifd_key, tag_no = DATE_TAGS[tag]
        updates[(ifd_key, tag_no)] = value + b"\x00"

    # Empty structure: header + IFD0 (Exif pointer only) + Exif sub-IFD.
    order = "<"
    placeholder = struct.pack(order + "I", 0)
    ifd0 = [(0x8769, 4, 1, placeholder)]
    parsed = {"order": order, "ifd0": ifd0, "subifds": {0x8769: []}}
    new_tiff = _serialize_tiff(parsed, updates)
    segment = (b"\xff\xe1"
               + struct.pack(">H", len(new_tiff) + 8)
               + b"Exif\x00\x00" + new_tiff)

    try:
        # Insert right after the SOI; APP1 before any other segment is
        # valid and is what fresh EXIF looks like in most writers.
        path.write_bytes(data[:2] + segment + data[2:])
    except OSError as error:
        return [f"Error: {error} ({path.name})"]
    return []


def _serialize_tiff(parsed: dict, updates: dict) -> bytes:
    """Rebuild the TIFF with updates applied; returns the new bytes.

    Entries keep their type/count/data; updated and new tags get ASCII
    type with the given value. Every offset is recomputed. Sub-IFD
    pointers and the thumbnail pointer are relocated.
    """
    order = parsed["order"]
    e = order
    tiff = parsed.get("source") or b""

    def final_entries(entries, ifd_key):
        """Apply updates/adds to one IFD's entries, sorted by tag.

        Each entry becomes [tag, type, count, raw4, new_value-or-None].
        """
        out = []
        seen = set()
        for tag, typ, cnt, raw in entries:
            if (ifd_key, tag) in updates:
                out.append([tag, 2, len(updates[(ifd_key, tag)]),
                            None, updates[(ifd_key, tag)]])
                seen.add(tag)
            else:
                out.append([tag, typ, cnt, raw, None])
        for (key, tag), value in updates.items():
            if key == ifd_key and tag not in seen:
                out.append([tag, 2, len(value), None, value])
        out.sort(key=lambda item: item[0])
        return out

    ifd0_out = final_entries(parsed["ifd0"], 0)
    subs_out = {k: final_entries(v, k) for k, v in parsed["subifds"].items()}

    # Layout: header | IFD0 | sub-IFDs (sorted) | blob region.
    ifd0_size = 2 + 12 * len(ifd0_out) + 4
    sub_offs = {}
    blob_base = 8 + ifd0_size
    for key in sorted(subs_out):
        sub_offs[key] = blob_base
        blob_base += 2 + 12 * len(subs_out[key]) + 4

    # The thumbnail (IFD0 0x0201) is an offset whose payload runs to the
    # end of the old TIFF; copy it so the rebuilt segment stays valid.
    thumb_payload = b""
    for tag, _typ, _cnt, raw in parsed["ifd0"]:
        if tag == 0x0201:
            off = struct.unpack_from(e + "I", raw, 0)[0]
            thumb_payload = tiff[off:]
            break

    # Assign blob offsets in deterministic order (IFD0 first, then
    # sub-IFDs sorted). Offsets are known before any bytes are written.
    blob_offsets = {}
    cursor = blob_base

    def assign(entries, ifd_key):
        nonlocal cursor
        for idx, entry in enumerate(entries):
            tag, typ, cnt, raw, newval = entry
            if newval is not None:
                blob_offsets[(ifd_key, idx)] = cursor
                cursor += len(newval)
            elif tag == 0x0201:
                blob_offsets[(ifd_key, idx)] = cursor
                cursor += len(thumb_payload)
            elif tag in _SUBIFD_POINTERS:
                continue  # Pointer value, written inline.
            elif cnt * 4 <= 4:
                continue  # Inline data.
            else:
                off = struct.unpack_from(e + "I", raw, 0)[0]
                blob_offsets[(ifd_key, idx)] = cursor
                cursor += len(tiff[off:off + cnt]) if tiff else cnt

    assign(ifd0_out, 0)
    for key in sorted(subs_out):
        assign(subs_out[key], key)

    def blob_data(ifd_key, idx, entry):
        _tag, _typ, cnt, raw, newval = entry
        if newval is not None:
            return newval
        if entry[0] == 0x0201:
            return thumb_payload
        off = struct.unpack_from(e + "I", raw, 0)[0]
        return tiff[off:off + cnt] if tiff else b""

    def write_ifd(entries, ifd_key):
        block = struct.pack(e + "H", len(entries))
        for idx, (tag, typ, cnt, raw, newval) in enumerate(entries):
            if newval is not None:
                block += struct.pack(e + "HHI", tag, 2, cnt) \
                    + struct.pack(e + "I", blob_offsets[(ifd_key, idx)])
            elif tag in _SUBIFD_POINTERS and typ == 4 and cnt == 1:
                block += struct.pack(e + "HHI", tag, typ, cnt) \
                    + struct.pack(e + "I", sub_offs[tag])
            elif tag == 0x0201:
                block += struct.pack(e + "HHI", tag, typ, cnt) \
                    + struct.pack(e + "I", blob_offsets[(ifd_key, idx)])
            elif cnt * 4 <= 4:
                block += struct.pack(e + "HHI", tag, typ, cnt) + raw
            else:
                block += struct.pack(e + "HHI", tag, typ, cnt) \
                    + struct.pack(e + "I", blob_offsets[(ifd_key, idx)])
        return block + struct.pack(e + "I", 0)

    out = bytearray()
    out += b"MM" if e == ">" else b"II"
    out += struct.pack(e + "HI", 42, 8)
    out += write_ifd(ifd0_out, 0)
    for key in sorted(subs_out):
        out += write_ifd(subs_out[key], key)
    # Write blobs in offset order.
    blob_chunks = []
    for ifd_key in [0] + sorted(subs_out):
        entries = ifd0_out if ifd_key == 0 else subs_out[ifd_key]
        for idx, entry in enumerate(entries):
            if (ifd_key, idx) in blob_offsets:
                blob_chunks.append((blob_offsets[(ifd_key, idx)],
                                    blob_data(ifd_key, idx, entry)))
    blob_chunks.sort(key=lambda item: item[0])
    for _off, chunk in blob_chunks:
        out += chunk
    return bytes(out)