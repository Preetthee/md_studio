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
engine treats every other format. Offset tags (OffsetTimeOriginal etc.)
are left untouched.

Pure logic only — no UI imports.
"""

import re
import struct
from datetime import datetime, timezone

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

    `resolved` is a list of (tag, 19-byte ASCII value) pairs. Returns
    (patches, updates, all_patchable):

    - patches: [(tiff_relative_offset, 20_bytes)] for entries that can be
      overwritten in place (ASCII type, value slot of 20+ bytes).
    - updates: {(ifd_key, tag): 20_bytes} covering every target, needed by
      the rebuild path.
    - all_patchable: True when every target has an in-place slot.

    Patch offsets are relative to the start of the TIFF block; the caller
    adds the block's position inside its container.
    """
    patches = []
    updates = {}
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
                off = struct.unpack_from(parsed["order"] + "I", raw, 0)[0]
                patches.append((off, value + b"\x00"))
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
    parsed = {"order": order, "ifd0": ifd0, "subifds": {0x8769: []}}
    return _serialize_tiff(parsed, updates)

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