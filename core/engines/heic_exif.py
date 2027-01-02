"""HEIC/HEIF Exif date support for the built-in engine (Phase D2).

Pure-Python reading and writing of the Exif date tags inside HEIF
containers (HEIC/HEIF files), with no dependencies. ExifTool handles HEIC
through its QuickTime machinery, so the container layouts below are pinned
to its source (ParseItemLocation, ParseItemInfoEntry and the Exif-item
extraction in QuickTime.pm) and confirmed empirically against ExifTool
13.64/13.69 on a real Samsung file and an ExifTool-rewritten copy.

Container layout (ISO-BMFF):

- Top-level boxes are walked to find `meta`; its children start after an
  extra 4-byte version/flags word.
- Inside `meta`, `iinf` lists the items (each an `infe` box carrying the
  item ID and a 4-character type); the item typed 'Exif' holds the Exif
  metadata, and `iloc` gives every item's byte extents.
- `iloc` layout (ExifTool oracle): version(1)+flags(3), then siz16(2)
  packing offset/length/base/index sizes (one nibble each, high to low),
  then the entry count (u16 below version 2, u32 at version 2+), then per
  item: item ID (u16/u32 by version), construction method (u16 at
  version 1+), data reference index (u16), base offset, extent count
  (u16), then the extents.

Exif payload variants seen in the wild (ExifTool's branches plus the
Android camera form):

- raw TIFF ("II*\\0" / "MM\\0*")
- "Exif\\0\\0" + TIFF
- 4-byte big-endian length prefix n, then the header bytes and TIFF
  (ExifTool skips 4+n bytes; n == 10 with an "\\xff\\xe1" APP1 header is
  the Android camera variant, and 4+n still lands on the TIFF)

Construction method 0 stores file-absolute extents; method 1 is relative
to the `idat` payload; anything higher, a non-zero data reference index,
or a malformed container is reported honestly as unsupported.

Writing policy mirrors the JPEG engine:

- When every target tag exists with a writable 20-byte slot, the values
  are patched in place at their file offsets; the file size is unchanged.
- Otherwise the Exif item's payload is rebuilt: a payload that fits the
  old extent shrinks the iloc extent in place (leftover bytes become
  harmless dead space); a longer one inserts the overflow at the extent
  end and shifts the bytes after it, updating the mdat/idat/meta sizes
  and every absolute extent that pointed past the insertion point.
- When the container has no Exif item at all, a minimal one is created:
  a new infe/iloc entry pair plus the payload appended at the end of
  the file.

MediaCreateDate has no home in the HEIF family (ExifTool silently drops
it); core.capabilities marks it unwritable for .heic/.heif.

Pure logic only — no UI imports.
"""

import struct
from pathlib import Path

from core.engines.tiff_core import (
    DATE_TAGS, OFFSET_TAGS, _parse_tiff, _serialize_tiff,
    build_minimal_tiff, build_updates, classify_targets,
    existing_offset_tags, read_tiff_dates, resolve_target_values,
)

# The infe type string that identifies the Exif item.
_EXIF_ITEM_TYPE = "Exif"


def _iter_boxes(data: bytes, start: int, end: int):
    """Yield (offset, type, size, header_size) for boxes within [start, end).

    Handles 32-bit sizes, the 64-bit extended form (length == 1, whose
    8-byte size sits after the type) and open-ended boxes (length == 0,
    meaning "to the parent end"), mirroring the MP4 walker.
    """
    pos = start
    while pos + 8 <= end:
        size = struct.unpack_from(">I", data, pos)[0]
        header = 8
        if size == 1:
            if pos + 16 > end:
                return
            size = struct.unpack_from(">Q", data, pos + 8)[0]
            header = 16
        elif size == 0:
            size = end - pos
        if size < header or pos + size > end:
            return
        yield pos, data[pos + 4:pos + 8].decode("latin1"), size, header
        pos += size


def _find_box(data: bytes, start: int, end: int, wanted: str):
    """Return (offset, size, header_size) of the first `wanted` box, or None."""
    for pos, btype, size, header in _iter_boxes(data, start, end):
        if btype == wanted:
            return pos, size, header
    return None

def _parse_iinf(data: bytes, pos: int, size: int) -> dict:
    """Parse the item-info box; returns its version, items and count field.

    `items` maps item ID -> type string in file order. infe v0/v1 entries
    carry no type field (ExifTool behaves the same way: Type is only set
    for v2/v3), so they map to "" and are never picked as the Exif item.
    The returned dict has keys ver, items, count_pos and count_width.
    """
    payload = data[pos + 8: pos + size]
    result = {"ver": 0, "items": {}, "count_pos": pos + 12, "count_width": 2}
    if len(payload) < 8:
        return result
    version = payload[0]
    if version == 0:
        count_width, ip = 2, 6
    else:
        count_width, ip = 4, 8
    items = {}
    end = len(payload)
    while ip + 8 <= end:
        bsize = struct.unpack_from(">I", payload, ip)[0]
        if bsize < 8 or ip + bsize > end:
            break
        if payload[ip + 4:ip + 8] == b"infe":
            ver = payload[ip + 8]
            if ver in (0, 1):
                # No type field: ExifTool reads a string here and uses it
                # for Name/ContentType/ContentEncoding, never for Type.
                item_id = struct.unpack_from(">H", payload, ip + 12)[0]
                item_type = ""
            elif ver == 2:
                item_id = struct.unpack_from(">H", payload, ip + 12)[0]
                item_type = payload[ip + 16:ip + 20].decode("latin1")
            elif ver == 3:
                item_id = struct.unpack_from(">I", payload, ip + 12)[0]
                item_type = payload[ip + 18:ip + 22].decode("latin1")
            else:
                item_id, item_type = -1, ""
            if item_id >= 0:
                items[item_id] = item_type
        ip += bsize
    return {"ver": version, "items": items,
            "count_pos": pos + 12, "count_width": count_width}

def _parse_iloc(data: bytes, pos: int, size: int) -> dict:
    """Parse the item-location box; returns version, sizes, entries.

    `sizes` is (offset_size, length_size, base_size, index_size) in bytes.
    `entries` maps item ID -> a dict with the construction method, data
    reference index, base offset, the extents as stored (offset, length)
    pairs, and the file positions of every extent's offset and length
    fields (needed to edit iloc in place). The returned dict has keys
    ver, sizes, entries, count_pos and count_width.
    """
    val = data[pos + 8: pos + size]
    result = {"ver": 0, "sizes": (0, 0, 0, 0), "entries": {},
              "count_pos": pos + 14, "count_width": 2}
    if len(val) < 8:
        return result
    ver = val[0]
    siz = struct.unpack_from(">H", val, 4)[0]
    noff = siz >> 12
    nlen = (siz >> 8) & 0xF
    nbas = (siz >> 4) & 0xF
    nind = siz & 0xF
    result["sizes"] = (noff, nlen, nbas, nind)
    result["ver"] = ver
    result["count_width"] = 2 if ver < 2 else 4
    if ver < 2:
        if len(val) < 8:
            return result
        num = struct.unpack_from(">H", val, 6)[0]
        p = 8
    else:
        if len(val) < 10:
            return result
        num = struct.unpack_from(">I", val, 6)[0]
        p = 10

    entries = {}

    def varint(width):
        nonlocal p
        value = 0
        for _ in range(width):
            value = value * 256 + val[p]
            p += 1
        return value

    for _ in range(num):
        if p + 2 > len(val):
            break
        if ver < 2:
            item_id = struct.unpack_from(">H", val, p)[0]
            p += 2
        else:
            if p + 4 > len(val):
                break
            item_id = struct.unpack_from(">I", val, p)[0]
            p += 4
        if ver == 1 or ver == 2:
            if p + 2 > len(val):
                break
            const_meth = struct.unpack_from(">H", val, p)[0] & 0xF
            p += 2
        else:
            const_meth = 0
        if p + 2 > len(val):
            break
        data_ref = struct.unpack_from(">H", val, p)[0]
        p += 2
        base = varint(nbas)
        if p + 2 > len(val):
            break
        ext_num = struct.unpack_from(">H", val, p)[0]
        p += 2
        extents = []
        ext_fields = []
        for _ in range(ext_num):
            if ver == 1 or ver == 2:
                varint(nind)  # extent index: alignment only, never edited
            off_pos = pos + 8 + p
            off = varint(noff)
            len_pos = pos + 8 + p
            ln = varint(nlen)
            extents.append((off, ln))
            ext_fields.append((off_pos, len_pos))
            if not nlen:
                break  # ExifTool: length size 0 means one full extent.
        if extents:
            entries[item_id] = {"const_meth": const_meth,
                                "data_ref": data_ref, "base": base,
                                "extents": extents, "ext_fields": ext_fields}
    result["entries"] = entries
    return result

def _parse_container(data: bytes):
    """Walk far enough to answer our questions; None when hopeless.

    Returns a dict describing the container (box positions and sizes, the
    item tables, the Exif item when present) or None when the file is not
    a readable HEIF container. The "kind" key is "item" when an Exif item
    exists and "missing" when the container is valid but has none.
    """
    size = len(data)
    meta = _find_box(data, 0, size, "meta")
    if meta is None:
        return None
    mpos, msize, mhdr = meta
    mstart = mpos + 12  # meta is a fullbox: 8-byte header + version/flags
    mend = mpos + msize
    if mstart + 4 > mend:
        return None

    iinf = _find_box(data, mstart, mend, "iinf")
    iloc = _find_box(data, mstart, mend, "iloc")
    if iinf is None or iloc is None:
        return None
    idat = _find_box(data, mstart, mend, "idat")
    mdats = [(pos, bsize, bhdr)
             for pos, btype, bsize, bhdr in _iter_boxes(data, 0, size)
             if btype == "mdat"]
    mdat = mdats[0] if mdats else None

    iinf_info = _parse_iinf(data, iinf[0], iinf[1])
    iloc_info = _parse_iloc(data, iloc[0], iloc[1])

    idat_start = None
    if idat is not None:
        # idat is a plain box: the payload follows the box header.
        idat_start = idat[0] + idat[2]

    exif_id = None
    for item_id, item_type in iinf_info["items"].items():
        if item_type == _EXIF_ITEM_TYPE:
            exif_id = item_id  # later duplicates overwrite, like ExifTool
    exif = (iloc_info["entries"].get(exif_id)
            if exif_id is not None else None)

    return {
        "kind": "item" if exif is not None else "missing",
        "mpos": mpos, "msize": msize, "mhdr": mhdr,
        "mdat": mdat, "mdats": mdats,
        "idat": idat,
        "idat_start": idat_start,
        "iinf_pos": iinf[0], "iinf_size": iinf[1], "iinf_hdr": iinf[2],
        "iloc_pos": iloc[0], "iloc_size": iloc[1], "iloc_hdr": iloc[2],
        "iinf": iinf_info, "iloc": iloc_info,
        "exif": exif,
    }


def _extent_abs(info: dict, entry: dict, idx: int):
    """Absolute file offset of extent `idx`, or None when unresolvable.

    ExifTool semantics (QuickTime.pm): the stored offset plus the base
    offset, and additionally the idat payload start when the
    construction method is 1. Methods above 1 are unsupported.
    """
    if idx >= len(entry["extents"]):
        return None
    off, _ln = entry["extents"][idx]
    start = off + entry["base"]
    if entry["const_meth"] == 1:
        if info["idat_start"] is None:
            return None
        start += info["idat_start"]
    elif entry["const_meth"] > 1:
        return None
    return start

def _find_tiff_in_payload(payload: bytes):
    """Locate the TIFF block inside an Exif item payload.

    ExifTool's extraction branches, in the order it tries them:
    raw TIFF ("II*\\0" / "MM\\0*"), an "Exif\\0\\0" header, or a 4-byte
    big-endian length prefix n whose header bytes are skipped (ExifTool
    skips 4+n; the Android camera variant puts an APP1-style header in
    there, but 4+n lands on the TIFF either way). Returns
    (tiff_offset_in_payload, tiff_bytes) or None.
    """
    magics = (b"II*\x00", b"MM\x00\x2a")
    if len(payload) >= 8 and payload[:4] in magics:
        return 0, payload
    if len(payload) >= 14 and payload[:6] == b"Exif\x00\x00":
        return 6, payload[6:]
    if len(payload) >= 8:
        n = struct.unpack_from(">I", payload, 0)[0]
        if n >= 4 and len(payload) >= 4 + n:
            rest = payload[4 + n:]
            if len(rest) >= 8 and rest[:4] in magics:
                return 4 + n, rest
            if len(rest) >= 14 and rest[:6] == b"Exif\x00\x00":
                return 4 + n + 6, rest[6:]
    return None


def _read_exif_tiff(data: bytes, info: dict):
    """Return the Exif item's TIFF bytes, or None when unreadable.

    None covers every honest "no value" case: no Exif item, a non-zero
    data reference index (ExifTool: "not this file"), an unsupported
    construction method, missing extent length info, an unresolvable or
    overrunning extent, or a payload with no recognizable TIFF.
    """
    entry = info["exif"]
    if entry is None or entry["data_ref"] != 0:
        return None
    if entry["const_meth"] > 1:
        return None
    noff, nlen, _nbas, _nind = info["iloc"]["sizes"]
    if not noff or not nlen:
        return None
    payload = b""
    for idx in range(len(entry["extents"])):
        abs_start = _extent_abs(info, entry, idx)
        if abs_start is None:
            return None
        ln = entry["extents"][idx][1]
        if abs_start + ln > len(data):
            return None
        payload += data[abs_start:abs_start + ln]
    found = _find_tiff_in_payload(payload)
    return found[1] if found is not None else None


def read_heic_dates(path) -> dict:
    """Return {tag: value} for the Exif date tags present; {} on failure.

    Values are wall-clock strings ("YYYY:MM:DD HH:MM:SS"). All-zero dates
    count as unset, matching the JPEG engine and ExifTool.
    """
    path = Path(path)
    try:
        data = path.read_bytes()
    except OSError:
        return {}
    info = _parse_container(data)
    if info is None:
        return {}
    tiff = _read_exif_tiff(data, info)
    if tiff is None:
        return {}
    return read_tiff_dates(tiff)

def _payload_abs_pos(spans, rel: int, width: int = 20):
    """Absolute file offset for a payload-relative position, or None.

    `spans` is [(payload_start, abs_start, length), ...] per extent. None
    means the position (or the whole value slot of `width` bytes) does not
    sit inside a single extent, so it cannot be patched in place.
    """
    for p_start, abs_start, ln in spans:
        if p_start <= rel and rel + width <= p_start + ln:
            return abs_start + (rel - p_start)
    return None


def write_heic_dates(path, targets: list) -> list:
    """Apply (tag, datetime) pairs to one HEIC; returns error strings.

    Never raises for expected failures. When all targets can be patched
    in place the values are written with r+b (file size unchanged);
    otherwise the Exif item's payload is rebuilt and its iloc entry
    adjusted. The caller is responsible for restoring the file mtime
    (-P semantics) — this function only touches content.
    """
    path = Path(path)
    for tag, _dt in targets:
        if tag not in DATE_TAGS and tag not in OFFSET_TAGS:
            return [f"Error: Unknown tag '{tag}' ({path.name})"]

    try:
        data = path.read_bytes()
    except OSError as error:
        return [f"Error: {error} ({path.name})"]

    info = _parse_container(data)
    if info is None:
        return [f"Error: Cannot parse the HEIF container ({path.name})"]
    if info["kind"] == "missing":
        try:
            resolved = resolve_target_values(targets)
        except ValueError as error:
            return [f"Error: {error} ({path.name})"]
        return _create_exif_item(path, data, info, resolved)

    entry = info["exif"]
    if entry["data_ref"] != 0:
        return [f"Error: Exif item is not stored in this file "
                f"({path.name})"]
    if entry["const_meth"] > 1:
        return [f"Error: Unsupported item construction method "
                f"{entry['const_meth']} ({path.name})"]
    noff, nlen, _nbas, _nind = info["iloc"]["sizes"]
    if not noff or not nlen:
        return [f"Error: Exif item has no usable extent fields "
                f"({path.name})"]

    # Resolve every extent; the payload is their concatenation.
    payload = b""
    spans = []
    for idx in range(len(entry["extents"])):
        abs_start = _extent_abs(info, entry, idx)
        if abs_start is None:
            return [f"Error: Exif item extent offset is unresolvable "
                    f"({path.name})"]
        ln = entry["extents"][idx][1]
        if abs_start + ln > len(data):
            return [f"Error: Exif item extent runs past the end of the "
                    f"file ({path.name})"]
        spans.append((len(payload), abs_start, ln))
        payload += data[abs_start:abs_start + ln]

    found = _find_tiff_in_payload(payload)
    if found is None:
        # An empty or unreadable Exif item (for example the zero-length
        # placeholder ExifTool leaves after stripping all metadata) is
        # repointed at a fresh payload instead of failing the write.
        try:
            resolved = resolve_target_values(targets)
        except ValueError as error:
            return [f"Error: {error} ({path.name})"]
        return _replace_exif_extent(
            path, data, info, _minimal_exif_payload(resolved))
    tiff_off, tiff = found
    parsed = _parse_tiff(tiff)
    if parsed is None:
        return [f"Error: Cannot parse the Exif item ({path.name})"]

    try:
        resolved = resolve_target_values(
            targets, existing_offset_tags(parsed))
    except ValueError as error:
        return [f"Error: {error} ({path.name})"]
    patches, updates, all_patchable = classify_targets(parsed, resolved)

    try:
        if all_patchable:
            with path.open("r+b") as f:
                for rel, value in patches:
                    abs_pos = _payload_abs_pos(spans, tiff_off + rel)
                    if abs_pos is None:
                        return [f"Error: Exif value slot crosses an extent "
                                f"boundary ({path.name})"]
                    f.seek(abs_pos)
                    f.write(value)
        else:
            if len(spans) != 1:
                return [f"Error: Exif item spans multiple extents and "
                        f"cannot be rewritten ({path.name})"]
            new_payload = payload[:tiff_off] + _serialize_tiff(parsed, updates)
            _rewrite_payload(path, data, info, spans[0], new_payload)
    except (OSError, struct.error, ValueError, IndexError) as error:
        return [f"Error: {error} ({path.name})"]
    return []

def _write_be(buf, pos: int, width: int, value: int) -> None:
    """Write `value` big-endian into `width` bytes at `pos`."""
    buf[pos:pos + width] = value.to_bytes(width, "big", signed=False)


def _bump_box_size(buf, pos: int, header: int, delta: int) -> None:
    """Add `delta` to a box's size field (32-bit or 64-bit form).

    The size field is the first 4 bytes of every box; the 64-bit form
    keeps the marker there and carries the real 8-byte size at pos+8.
    """
    size_pos = pos if header == 8 else pos + 8
    _write_be(buf, size_pos, 4 if header == 8 else 8,
              int.from_bytes(buf[size_pos:size_pos + (4 if header == 8 else 8)],
                             "big") + delta)


def _rewrite_payload(path, data: bytes, info: dict, span,
                     new_payload: bytes) -> None:
    """Write a rebuilt Exif payload into the file, adjusting the iloc.

    `span` is (payload_start, abs_start, length) of the single extent.
    Shrink or equal: rewrite the payload in place, shrink the extent's
    length field, and leave the leftover bytes as harmless dead space —
    file size unchanged. Grow: insert the overflow at the extent end and
    shift everything after it, then fix every affected size field and
    every absolute extent offset that pointed past the insertion.
    """
    payload_pos, payload_len = span[1], span[2]
    delta = len(new_payload) - payload_len
    iloc_info = info["iloc"]
    noff, nlen, _nbas, _nind = iloc_info["sizes"]

    if delta <= 0:
        with path.open("r+b") as f:
            f.seek(payload_pos)
            f.write(new_payload)
            if delta < 0:
                len_pos = info["exif"]["ext_fields"][0][1]
                f.seek(len_pos)
                f.write((payload_len + delta).to_bytes(nlen, "big"))
        return

    # Grow: build the whole new file. The head of the new payload
    # replaces the old one in place; the overflow is inserted at the
    # extent end; every later byte shifts by delta.
    insert_pos = payload_pos + payload_len
    overflow = new_payload[payload_len:]
    buf = bytearray(data[:payload_pos] + new_payload[:payload_len]
                    + overflow + data[insert_pos:])

    def shifted(p: int) -> int:
        return p + delta if p >= insert_pos else p

    # Grow the size of every box whose content region holds the
    # insertion. Both boundaries are inclusive: an insertion at a box's
    # very end must be absorbed into the box - otherwise the overflow
    # bytes become dead space between boxes and desynchronise every box
    # walker (the android-style layout has the extent end exactly at the
    # mdat end). An insertion at a box's very start shifts the payload
    # inside the box, which must stay covered by the declared size.
    boxes = []
    for mdat_box in info.get("mdats") or (
            [info["mdat"]] if info.get("mdat") is not None else []):
        boxes.append((mdat_box[0], mdat_box[1], mdat_box[2]))
    if info["idat"] is not None:
        boxes.append((info["idat"][0], info["idat"][1], info["idat"][2]))
    boxes.append((info["mpos"], info["msize"], info["mhdr"]))
    boxes.append((info["iinf_pos"], info["iinf_size"], info["iinf_hdr"]))
    boxes.append((info["iloc_pos"], info["iloc_size"], info["iloc_hdr"]))
    for bpos, bsize, bhdr in boxes:
        if bpos + bhdr <= insert_pos <= bpos + bsize:
            _bump_box_size(buf, bpos, bhdr, delta)

    # Bump every stored extent offset whose resolved value moved. The
    # stored field itself sits at a recorded position; both move past
    # the insertion together.
    for _item_id, ent in iloc_info["entries"].items():
        for idx, (off, _ln) in enumerate(ent["extents"]):
            resolved = off + ent["base"]
            if ent["const_meth"] == 1:
                if info["idat_start"] is None:
                    continue
                # An insertion before idat moves the whole idat payload
                # as a unit, so idat-relative offsets do not change.
                if insert_pos <= info["idat_start"]:
                    continue
                resolved += info["idat_start"]
            elif ent["const_meth"] > 1:
                continue  # Unknown base semantics: leave untouched.
            if resolved >= insert_pos:
                _off_pos, _len_pos = ent["ext_fields"][idx]
                _write_be(buf, shifted(_off_pos), noff, off + delta)

    # The rebuilt item's own extent length.
    _len_pos = info["exif"]["ext_fields"][0][1]
    _write_be(buf, shifted(_len_pos), nlen, payload_len + delta)

    path.write_bytes(bytes(buf))

def _minimal_exif_payload(resolved: list) -> bytes:
    """Canonical Exif payload: 4-byte header length n=6, "Exif\\0\\0", TIFF."""
    return (struct.pack(">I", 6) + b"Exif\x00\x00"
            + build_minimal_tiff(build_updates(resolved)))


def _close_open_tail_box(data: bytes) -> bytes:
    """Give a trailing size-0 top-level box its real size before appending.

    An open-ended box (size 0, "to end of file") would otherwise swallow
    the new mdat box appended after it and desynchronise the container.
    """
    boxes = list(_iter_boxes(data, 0, len(data)))
    if not boxes:
        return data
    pos, _btype, size, _hdr = boxes[-1]
    if pos + size != len(data):
        return data
    if struct.unpack_from(">I", data, pos)[0] != 0:
        return data
    buf = bytearray(data)
    struct.pack_into(">I", buf, pos, size)
    return bytes(buf)


def _append_mdat(payload: bytes) -> bytes:
    """A new top-level mdat box carrying an item payload."""
    return struct.pack(">I", 8 + len(payload)) + b"mdat" + payload


def _replace_exif_extent(path, data: bytes, info: dict,
                         payload: bytes) -> list:
    """Point an empty/unparseable single-extent Exif item at a new payload.

    Appends the payload inside a fresh mdat box and rewrites the existing
    item's extent offset/length fields in place, so every other item and
    box stays untouched. Used when an Exif item entry exists but carries
    no readable TIFF (e.g. a zero-length placeholder).
    """
    entry = info["exif"]
    if entry is None or len(entry["extents"]) != 1:
        return [f"Error: Cannot parse the Exif item ({path.name})"]
    noff, nlen, _nbas, _nind = info["iloc"]["sizes"]
    if not noff or not nlen:
        return [f"Error: iloc has no offset or length fields; cannot add "
                f"an Exif item ({path.name})"]

    try:
        data = _close_open_tail_box(data)
        payload_pos = len(data) + 8  # inside the appended mdat
        stored = payload_pos - entry["base"]
        if entry["const_meth"] == 1:
            if info["idat_start"] is None:
                return [f"Error: Cannot parse the Exif item ({path.name})"]
            stored -= info["idat_start"]
        if stored < 0:
            return [f"Error: Cannot resolve the new Exif offset "
                    f"({path.name})"]
        off_bytes = stored.to_bytes(noff, "big")
        len_bytes = len(payload).to_bytes(nlen, "big")
        off_pos, len_pos = entry["ext_fields"][0]
        buf = bytearray(data)
        buf[off_pos:off_pos + noff] = off_bytes
        buf[len_pos:len_pos + nlen] = len_bytes
        buf += _append_mdat(payload)
        path.write_bytes(bytes(buf))
    except (OSError, OverflowError, struct.error, ValueError) as error:
        return [f"Error: {error} ({path.name})"]
    return []


def _create_exif_item(path, data: bytes, info: dict, resolved: list) -> list:
    """Create a minimal Exif item where the container has none.

    Appends an infe v2 box at the end of iinf, a matching iloc entry at
    the end of iloc (same version, same field widths), and the payload
    (the canonical 4-byte header length + "Exif\\0\\0" + minimal TIFF)
    inside a new mdat box at the end of the file. Every box size, entry
    count and existing absolute extent offset is adjusted.
    """
    iloc_info = info["iloc"]
    ver = iloc_info["ver"]
    noff, nlen, nbas, nind = iloc_info["sizes"]
    if not noff or not nlen:
        return [f"Error: iloc has no offset or length fields; cannot add "
                f"an Exif item ({path.name})"]

    data = _close_open_tail_box(data)
    payload = _minimal_exif_payload(resolved)

    items = info["iinf"]["items"]
    new_id = (max(items) + 1) if items else 1

    # infe v2: size, type, version 2, flags, item ID, protection, type 4cc.
    infe = (struct.pack(">I", 20) + b"infe" + bytes((2, 0, 0, 0))
            + struct.pack(">HH", new_id, 0) + b"Exif")

    # iloc entry: item ID (width by version), optional construction
    # method, data reference index, base offset, one extent. The offset
    # value is known before assembly: both boxes are inserted before EOF,
    # and the payload sits 8 bytes into the mdat box appended after them.
    entry = struct.pack(">H" if ver < 2 else ">I", new_id)
    if ver in (1, 2):
        entry += struct.pack(">H", 0)  # construction method 0 (absolute)
    entry += struct.pack(">H", 0)      # data reference index 0
    entry += b"\x00" * nbas            # base offset
    entry += struct.pack(">H", 1)      # one extent
    if ver in (1, 2):
        entry += b"\x00" * nind        # extent index
    payload_pos = len(data) + len(infe) + len(entry) + noff + nlen + 8
    try:
        entry += payload_pos.to_bytes(noff, "big")
        entry += len(payload).to_bytes(nlen, "big")
    except OverflowError as error:
        return [f"Error: {error} ({path.name})"]

    iinf_end = info["iinf_pos"] + info["iinf_size"]
    iloc_end = info["iloc_pos"] + info["iloc_size"]

    def shift_amount(p: int) -> int:
        d = 0
        if p >= iinf_end:
            d += len(infe)
        if p >= iloc_end:
            d += len(entry)
        return d

    def shifted(p: int) -> int:
        return p + shift_amount(p)

    try:
        if iinf_end <= iloc_end:
            buf = bytearray(data[:iinf_end] + infe
                            + data[iinf_end:iloc_end] + entry
                            + data[iloc_end:])
        else:  # Defensive: iloc before iinf in the container.
            buf = bytearray(data[:iloc_end] + entry
                            + data[iloc_end:iinf_end] + infe
                            + data[iinf_end:])
        buf += _append_mdat(payload)

        # Grow the two metadata boxes and their parent. The recorded
        # positions are pre-insertion file offsets, so run them through
        # `shifted` like every other editable field.
        _bump_box_size(buf, shifted(info["iinf_pos"]), info["iinf_hdr"],
                       len(infe))
        _bump_box_size(buf, shifted(info["iloc_pos"]), info["iloc_hdr"],
                       len(entry))
        _bump_box_size(buf, shifted(info["mpos"]), info["mhdr"],
                       len(infe) + len(entry))

        # Bump both entry counts (their fields sit before the insertions,
        # but `shifted` keeps this correct for odd container orders).
        for side in ("iinf", "iloc"):
            cpos = shifted(info[side]["count_pos"])
            cw = info[side]["count_width"]
            value = int.from_bytes(buf[cpos:cpos + cw], "big") + 1
            _write_be(buf, cpos, cw, value)

        # Shift every existing extent offset that points past an
        # insertion. Method 1 offsets are relative to idat, whose own
        # start shifts too, so subtract that movement.
        idat_shift = (shift_amount(info["idat_start"])
                      if info["idat_start"] is not None else 0)
        for _item_id, ent in iloc_info["entries"].items():
            for idx, (off, _ln) in enumerate(ent["extents"]):
                if ent["const_meth"] == 1:
                    if info["idat_start"] is None:
                        continue
                    resolved_abs = off + ent["base"] + info["idat_start"]
                    base_shift = idat_shift
                elif ent["const_meth"] > 1:
                    continue  # Unknown base semantics: leave untouched.
                else:
                    resolved_abs = off + ent["base"]
                    base_shift = 0
                d = shift_amount(resolved_abs) - base_shift
                if d:
                    off_pos = ent["ext_fields"][idx][0]
                    _write_be(buf, shifted(off_pos), noff, off + d)

        path.write_bytes(bytes(buf))
    except (OSError, OverflowError, struct.error, ValueError) as error:
        return [f"Error: {error} ({path.name})"]
    return []