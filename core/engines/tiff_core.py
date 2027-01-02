"""Shared TIFF/EXIF machinery for the built-in engine (Phase D2 refactor).

Payload-agnostic reading and rebuilding of Exif TIFF blocks, used by both
jpeg_exif (the APP1 segment inside a JPEG) and heic_exif (the Exif item
inside an ISO-BMFF HEIC container). Tag locations pinned from the ExifTool
source (EXIF.pm) and confirmed empirically with ExifTool 13.64/13.69:

- IFD0    0x0132 -> ModifyDate       ("DateTime" in the EXIF spec)
- ExifIFD 0x9003 -> DateTimeOriginal
- ExifIFD 0x9004 -> CreateDate       ("DateTimeDigitized" in the EXIF spec)

All three are writable ASCII strings ("YYYY:MM:DD HH:MM:SS"). Values are
written as wall-clock strings with no timezone offset, matching how this
engine treats every other format. The matching ExifIFD offset tags
(OffsetTime/OffsetTimeOriginal/OffsetTimeDigitized) are updated in the
same write so a rewritten date never keeps a stale timezone from the old
capture (a common cause of Google Photos showing shifted hours).

Pure logic only — no UI imports.
"""

import re
import struct
from datetime import datetime

from core.metadata import offset_text_for_datetime

# Canonical tag -> (ifd key, tag number). Ifd key 0 is IFD0; 0x8769 is the
# Exif sub-IFD referenced from IFD0.
DATE_TAGS = {
    "ModifyDate": (0, 0x0132),
    "DateTimeOriginal": (0x8769, 0x9003),
    "CreateDate": (0x8769, 0x9004),
}

# ExifIFD timezone-offset tags (EXIF 2.31), keyed by canonical name.
OFFSET_TAGS = {
    "OffsetTime": (0x8769, 0x9010),
    "OffsetTimeOriginal": (0x8769, 0x9011),
    "OffsetTimeDigitized": (0x8769, 0x9012),
}

_ALL_TAGS = {**DATE_TAGS, **OFFSET_TAGS}

# Date tag -> the offset tag that accompanies it.
OFFSET_FOR_DATE = {
    "ModifyDate": "OffsetTime",
    "DateTimeOriginal": "OffsetTimeOriginal",
    "CreateDate": "OffsetTimeDigitized",
}

_DATE_FORMAT = "%Y:%m:%d %H:%M:%S"
_DATE_RE = re.compile(r"^\d{4}:\d{2}:\d{2} \d{2}:\d{2}")
_OFFSET_RE = re.compile(r"^[+-]\d{2}:\d{2}$")

# IFD0 tags whose value is an offset to a sub-IFD inside the same TIFF.
_SUBIFD_POINTERS = frozenset({0x8769, 0x8825, 0xA005})

# Bytes per component for every TIFF field type (TIFF 6.0 section 2).
# Getting this wrong matters: RATIONAL is 8 bytes even with count 1, and
# an inline ASCII value of 2-4 bytes is stored in the offset field itself.
_TYPE_SIZES = {
    1: 1,   # BYTE
    2: 1,   # ASCII
    3: 2,   # SHORT
    4: 4,   # LONG
    5: 8,   # RATIONAL
    6: 1,   # SBYTE
    7: 1,   # UNDEFINED
    8: 2,   # SSHORT
    9: 4,   # SLONG
    10: 8,  # SRATIONAL
    11: 4,  # FLOAT
    12: 8,  # DOUBLE
    13: 4,  # IFD
}


def _type_size(typ: int) -> int:
    return _TYPE_SIZES.get(typ, 1)


def _entry_nbytes(typ: int, cnt: int) -> int:
    """Byte size of an entry's value: component size times count."""
    return _type_size(typ) * cnt


def _as_naive(dt: datetime) -> datetime:
    """Drop tzinfo while keeping the wall-clock time ExifTool writes."""
    return dt.replace(tzinfo=None)


def existing_offset_tags(parsed) -> set:
    """Names of OFFSET_TAGS entries already present in a parsed TIFF."""
    found = set()
    if not parsed:
        return found
    exif = parsed.get("subifds", {}).get(0x8769, [])
    present = {entry[0] for entry in exif}
    for name, (_ifd_key, tag_no) in OFFSET_TAGS.items():
        if tag_no in present:
            found.add(name)
    return found


def existing_date_tags(parsed) -> set:
    """Names of DATE_TAGS entries already present in a parsed TIFF."""
    found = set()
    if not parsed:
        return found
    ifd0 = {entry[0] for entry in parsed.get("ifd0", [])}
    exif = {entry[0] for entry in parsed.get("subifds", {}).get(0x8769, [])}
    for name, (ifd_key, tag_no) in DATE_TAGS.items():
        present = ifd0 if ifd_key == 0 else exif
        if tag_no in present:
            found.add(name)
    return found


def resolve_target_values(targets: list, existing_offsets=None) -> list:
    """Turn (tag, datetime-or-offset-text) targets into (tag, bytes) pairs.

    Date tags format their wall clock. Companion timezone-offset tags are
    updated only when they already exist in the file (`existing_offsets`
    from existing_offset_tags), or when explicitly requested: creating
    Exif 2.31 OffsetTime* tags in older EXIF data triggers validator
    warnings and is unnecessary for a file that never stored an offset.
    Explicit offset targets always win over the derived value. Raises
    ValueError on unknown tags or bad offsets.
    """
    allowed_auto = set(existing_offsets or ())
    resolved = []
    offsets = {}
    explicit = []
    for tag, value in targets:
        if tag in DATE_TAGS:
            resolved.append(
                (tag, _as_naive(value).strftime(_DATE_FORMAT).encode("ascii"))
            )
            off_tag = OFFSET_FOR_DATE[tag]
            if off_tag in allowed_auto and off_tag not in offsets \
                    and off_tag not in explicit:
                offsets[off_tag] = offset_text_for_datetime(value)
        elif tag in OFFSET_TAGS:
            text = str(value).strip()
            if not _OFFSET_RE.match(text):
                raise ValueError(f"Invalid timezone offset '{value}' "
                                 f"for {tag}")
            offsets[tag] = text
            if tag not in explicit:
                explicit.append(tag)
        else:
            raise ValueError(f"Unknown tag '{tag}'")
    for off_tag, value in offsets.items():
        resolved.append((off_tag, value.encode("ascii")))
    return resolved


def build_updates(resolved: list) -> dict:
    """Map resolved (tag, bytes) pairs to TIFF updates with NUL terminators."""
    updates = {}
    for tag, value in resolved:
        ifd_key, tag_no = _ALL_TAGS[tag]
        updates[(ifd_key, tag_no)] = value + b"\x00"
    return updates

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


def _next_ifd_offset(tiff: bytes, order: str, offset: int) -> int:
    """Offset of the IFD following the one at `offset`; 0 when absent."""
    if offset < 0 or offset + 2 > len(tiff):
        return 0
    count = struct.unpack_from(order + "H", tiff, offset)[0]
    pos = offset + 2 + 12 * count
    if pos + 4 > len(tiff):
        return 0
    return struct.unpack_from(order + "I", tiff, pos)[0]


def _entry_value(tiff: bytes, order: str, entry) -> bytes:
    """Resolve an entry's data bytes; short values are inline in raw4."""
    _tag, typ, cnt, raw = entry
    nbytes = _entry_nbytes(typ, cnt)
    if nbytes <= 4:
        return raw[:nbytes]
    off = struct.unpack_from(order + "I", raw, 0)[0]
    return tiff[off:off + nbytes]


def _parse_tiff(tiff: bytes):
    """Parse IFD0, its sub-IFDs and the thumbnail IFD; None when malformed.

    Sub-IFD pointers are followed recursively (ExifIFD 0x8769 contains the
    Interop IFD 0xA005, which a flat IFD0-only scan would miss). The
    thumbnail IFD chain (IFD1) is parsed too so rebuilds keep the embedded
    thumbnail instead of orphaning it.
    """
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
    seen_offsets = {ifd0_off}
    pending = [ifd0]
    while pending:
        entries = pending.pop(0)
        for tag, typ, cnt, raw in entries:
            if tag not in _SUBIFD_POINTERS or typ != 4 or cnt != 1:
                continue
            off = struct.unpack_from(order + "I", raw, 0)[0]
            if off == 0 or off in seen_offsets:
                continue
            parsed_sub = _parse_entries(tiff, order, off)
            if parsed_sub is not None:
                seen_offsets.add(off)
                subifds[tag] = parsed_sub
                pending.append(parsed_sub)

    ifd1 = None
    next_off = _next_ifd_offset(tiff, order, ifd0_off)
    if next_off and next_off not in seen_offsets:
        parsed_ifd1 = _parse_entries(tiff, order, next_off)
        if parsed_ifd1 is not None:
            ifd1 = parsed_ifd1
    return {"order": order, "ifd0": ifd0, "subifds": subifds,
            "ifd1": ifd1, "source": tiff}


def _find_entry(parsed, ifd_key: int, tag: int):
    """Return the entry tuple for a tag in one IFD, or None."""
    entries = parsed["ifd0"] if ifd_key == 0 else parsed["subifds"].get(ifd_key)
    if entries is None:
        return None
    for entry in entries:
        if entry[0] == tag:
            return entry
    return None


def read_tiff_dates(tiff: bytes) -> dict:
    """Return {tag: value} for the Exif date tags present in one TIFF.

    Values are wall-clock strings ("YYYY:MM:DD HH:MM:SS"), optionally with
    subseconds, matching ExifTool's display. All-zero dates count as unset.
    """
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

def classify_targets(parsed: dict, resolved: list):
    """Split (tag, value) pairs into in-place patches and rebuild updates.

    `resolved` is a list of (tag, ASCII value bytes) pairs (no NUL). Returns
    (patches, updates, all_patchable):

    - patches: [(tiff_relative_offset, stored_bytes)] for entries that can
      be overwritten in place (ASCII type, value slot large enough).
    - updates: {(ifd_key, tag): stored_bytes} covering every target, needed
      by the rebuild path.
    - all_patchable: True when every target has an in-place slot.

    Patch offsets are relative to the start of the TIFF block; the caller
    adds the block's position inside its container.
    """
    patches = []
    updates = {}
    all_patchable = True
    source = parsed.get("source") or b""
    for tag, value in resolved:
        ifd_key, tag_no = _ALL_TAGS[tag]
        stored = value if value.endswith(b"\x00") else value + b"\x00"
        updates[(ifd_key, tag_no)] = stored
        entry = _find_entry(parsed, ifd_key, tag_no)
        if entry is not None:
            _t, typ, cnt, raw = entry
            # Inline values (<= 4 bytes) cannot hold a date or offset.
            if typ == 2 and cnt >= len(stored) and len(stored) > 4:
                off = struct.unpack_from(parsed["order"] + "I", raw, 0)[0]
                if 0 <= off and off + len(stored) <= len(source):
                    patches.append((off, stored))
                    continue
        all_patchable = False
    return patches, updates, all_patchable


def build_minimal_tiff(updates: dict) -> bytes:
    """Build a fresh TIFF carrying only the given updates.

    Empty structure: header + IFD0 (Exif pointer only) + Exif sub-IFD.
    Used when a file has no Exif block at all.
    """
    order = "<"
    placeholder = struct.pack(order + "I", 0)
    ifd0 = [(0x8769, 4, 1, placeholder)]
    parsed = {"order": order, "ifd0": ifd0, "subifds": {0x8769: []},
              "ifd1": None}
    return _serialize_tiff(parsed, updates)

def _serialize_tiff(parsed: dict, updates: dict) -> bytes:
    """Rebuild the TIFF with updates applied; returns the new bytes.

    Entries keep their type/count/data; updated and new tags get ASCII
    type with the given value. Every offset is recomputed. Sub-IFD
    pointers (including the Interop IFD inside ExifIFD) and the IFD1
    thumbnail pointer are relocated. Blob offsets are word-aligned, as
    the TIFF spec and ExifTool's validator expect.
    """
    order = parsed["order"]
    e = order
    tiff = parsed.get("source") or b""

    ifd0_entries = list(parsed["ifd0"])
    sub_entries = {k: list(v) for k, v in parsed.get("subifds", {}).items()}
    # A file may have an IFD0 with no ExifIFD pointer at all; create the
    # sub-IFD when a date update needs it instead of silently dropping it.
    if 0x8769 not in sub_entries and any(key == 0x8769
                                         for key, _tag in updates):
        sub_entries[0x8769] = []
        if not any(entry[0] == 0x8769 for entry in ifd0_entries):
            ifd0_entries.append((0x8769, 4, 1, b"\x00\x00\x00\x00"))
    ifd1_entries = parsed.get("ifd1")

    def final_entries(entries, ifd_key):
        """Apply updates/adds to one IFD's entries, sorted by tag.

        Each entry becomes [tag, type, count, raw4, new_value-or-None].
        """
        out = []
        seen = set()
        for tag, typ, cnt, raw in entries:
            if (ifd_key, tag) in updates:
                value = updates[(ifd_key, tag)]
                out.append([tag, 2, len(value), raw, value])
                seen.add(tag)
            else:
                out.append([tag, typ, cnt, raw, None])
        for (key, tag), value in updates.items():
            if key == ifd_key and tag not in seen:
                out.append([tag, 2, len(value), b"\x00\x00\x00\x00", value])
        out.sort(key=lambda item: item[0])
        return out

    ifd0_out = final_entries(ifd0_entries, 0)
    subs_out = {k: final_entries(v, k) for k, v in sub_entries.items()}
    ifd1_out = (final_entries(ifd1_entries, -1)
                if ifd1_entries is not None else None)

    # Locate the embedded JPEG thumbnail: 0x0201 is its offset, 0x0202 its
    # length. It normally lives in IFD1; older files may put it in IFD0.
    thumb_payload = b""
    has_thumb = False
    thumb_sources = ([ifd1_entries] if ifd1_entries is not None else []) \
        + [ifd0_entries]
    for entries in thumb_sources:
        ptr = None
        length = None
        for tag, typ, cnt, raw in entries:
            if typ != 4 or cnt != 1:
                continue
            if tag == 0x0201:
                ptr = struct.unpack_from(e + "I", raw, 0)[0]
            elif tag == 0x0202:
                length = struct.unpack_from(e + "I", raw, 0)[0]
        if ptr is not None and ptr < len(tiff):
            if length is None or ptr + length > len(tiff):
                length = len(tiff) - ptr
            thumb_payload = tiff[ptr:ptr + length]
            has_thumb = True
            break

    def is_thumb_pointer(tag, typ, cnt):
        return has_thumb and tag == 0x0201 and typ == 4 and cnt == 1

    # Layout: header | IFD0 | sub-IFDs (sorted) | IFD1 | blob region.
    ifd0_size = 2 + 12 * len(ifd0_out) + 4
    sub_offs = {}
    cursor = 8 + ifd0_size
    for key in sorted(subs_out):
        sub_offs[key] = cursor
        cursor += 2 + 12 * len(subs_out[key]) + 4
    ifd1_off = cursor if ifd1_out is not None else 0
    if ifd1_out is not None:
        cursor += 2 + 12 * len(ifd1_out) + 4
    blob_base = cursor

    # Assign blob offsets in deterministic order (IFD0, sub-IFDs, IFD1).
    # Each blob occupies an even number of bytes so every offset aligns.
    blob_offsets = {}
    cursor = blob_base
    thumb_blob_offset = None

    def _align(size: int) -> int:
        return size + (size & 1)

    def assign(entries, ifd_key):
        nonlocal cursor, thumb_blob_offset
        for idx, entry in enumerate(entries):
            tag, typ, cnt, _raw, newval = entry
            if (tag in _SUBIFD_POINTERS and typ == 4 and cnt == 1
                    and ifd_key != -1 and tag in subs_out):
                continue  # Relocated pointer, stored inline.
            if is_thumb_pointer(tag, typ, cnt):
                if thumb_blob_offset is None:
                    thumb_blob_offset = cursor
                    cursor += _align(len(thumb_payload))
                blob_offsets[(ifd_key, idx)] = thumb_blob_offset
                continue
            if newval is not None:
                blob_offsets[(ifd_key, idx)] = cursor
                cursor += _align(len(newval))
                continue
            nbytes = _entry_nbytes(typ, cnt)
            if nbytes <= 4:
                continue  # Inline data lives in raw4.
            blob_offsets[(ifd_key, idx)] = cursor
            cursor += _align(nbytes)

    assign(ifd0_out, 0)
    for key in sorted(subs_out):
        assign(subs_out[key], key)
    if ifd1_out is not None:
        assign(ifd1_out, -1)

    def blob_data(entry):
        tag, typ, cnt, raw, newval = entry
        if is_thumb_pointer(tag, typ, cnt):
            return thumb_payload
        if newval is not None:
            return newval
        off = struct.unpack_from(e + "I", raw, 0)[0]
        nbytes = _entry_nbytes(typ, cnt)
        chunk = tiff[off:off + nbytes] if tiff else b""
        if len(chunk) < nbytes:
            chunk = chunk + b"\x00" * (nbytes - len(chunk))
        return chunk

    def write_ifd(entries, ifd_key, next_offset):
        block = struct.pack(e + "H", len(entries))
        for idx, (tag, typ, cnt, raw, newval) in enumerate(entries):
            if (tag in _SUBIFD_POINTERS and typ == 4 and cnt == 1
                    and ifd_key != -1 and tag in subs_out):
                block += struct.pack(e + "HHI", tag, typ, cnt) \
                    + struct.pack(e + "I", sub_offs[tag])
            elif is_thumb_pointer(tag, typ, cnt):
                block += struct.pack(e + "HHI", tag, typ, cnt) \
                    + struct.pack(e + "I", blob_offsets[(ifd_key, idx)])
            elif newval is not None:
                block += struct.pack(e + "HHI", tag, 2, cnt) \
                    + struct.pack(e + "I", blob_offsets[(ifd_key, idx)])
            elif _entry_nbytes(typ, cnt) <= 4:
                block += struct.pack(e + "HHI", tag, typ, cnt) + raw
            else:
                block += struct.pack(e + "HHI", tag, typ, cnt) \
                    + struct.pack(e + "I", blob_offsets[(ifd_key, idx)])
        return block + struct.pack(e + "I", next_offset)

    out = bytearray()
    out += b"MM" if e == ">" else b"II"
    out += struct.pack(e + "HI", 42, 8)
    out += write_ifd(ifd0_out, 0, ifd1_off)
    for key in sorted(subs_out):
        out += write_ifd(subs_out[key], key, 0)
    if ifd1_out is not None:
        out += write_ifd(ifd1_out, -1, 0)

    # Write blobs in offset order, padded to the aligned footprint.
    chunks = {}
    for ifd_key, entries in [(0, ifd0_out)] \
            + [(key, subs_out[key]) for key in sorted(subs_out)] \
            + ([(-1, ifd1_out)] if ifd1_out is not None else []):
        for idx, entry in enumerate(entries):
            if (ifd_key, idx) not in blob_offsets:
                continue
            off = blob_offsets[(ifd_key, idx)]
            if off in chunks:
                continue
            data = blob_data(entry)
            if len(data) & 1:
                data += b"\x00"
            chunks[off] = data
    for off in sorted(chunks):
        out += chunks[off]
    return bytes(out)