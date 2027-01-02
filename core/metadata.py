"""Read and interpret engine metadata; expose normalized timestamp fields.

Pure logic only — no UI imports. The engine (core.engines.MetadataEngine) is
injected so tests can stub it out and any engine implementation works.
"""

from datetime import datetime, timedelta

# The four canonical date fields MD Studio cares about.
TIMESTAMP_FIELDS = ("DateTimeOriginal", "CreateDate", "ModifyDate", "MediaCreateDate")

# Tag groups searched first, in this precedence order. A photo's EXIF date
# wins over an unrelated group's ModifyDate.
PREFERRED_GROUPS = ("EXIF", "QuickTime", "XMP")

# ExifTool writes dates like "2024:05:10 13:22:11", optionally with an
# offset like "+02:00".
_EMBEDDED_DATE_FORMATS = ("%Y:%m:%d %H:%M:%S%z", "%Y:%m:%d %H:%M:%S")


def read_metadata(engine, path) -> dict:
    """Read one file's metadata via the injected engine.

    Returns a dict keyed by tag group (e.g. {"EXIF": {...}, "QuickTime":
    {...}}), or {} when the file cannot be read. Never raises.
    """
    return engine.read_metadata_json(path)


def get_timestamp_fields(meta: dict) -> dict:
    """Return {field: value-or-None} for the canonical date fields.

    Handles both flat (-json) and grouped (-G -G1) ExifTool output, and
    matches tags case-insensitively by their base name, so "xmp:CreateDate"
    is recognized as "CreateDate". Group precedence follows
    PREFERRED_GROUPS; within a group the first non-empty value wins.
    """
    found = {field: None for field in TIMESTAMP_FIELDS}
    if not isinstance(meta, dict):
        return found

    def consider(base_name: str, value) -> None:
        if base_name in found and found[base_name] is None and value:
            found[base_name] = str(value)

    # Walk preferred groups first, then any remaining groups.
    ordered = [name for name in PREFERRED_GROUPS if name in meta]
    ordered += [name for name in meta if name not in PREFERRED_GROUPS]

    for group in ordered:
        content = meta.get(group)
        if isinstance(content, dict):
            for tag, value in content.items():
                consider(str(tag).split(":")[-1], value)
        else:
            # Flat output: the top-level key is the tag itself.
            consider(str(group).split(":")[-1], content)

    return found


def compare_timestamps(file_info, timestamps: dict) -> dict:
    """Compare embedded timestamps against the filesystem modify date.

    Returns {field: {"value": str-or-None, "matches_file_modified":
    bool-or-None}}. A field with no embedded value, or one that cannot be
    parsed, gets matches_file_modified=None so the UI can render a
    placeholder instead of a false mismatch.
    """
    file_date = file_info.file_modify_date
    comparison = {}
    for field, value in timestamps.items():
        if value is None:
            comparison[field] = {"value": None, "matches_file_modified": None}
            continue
        comparison[field] = {
            "value": value,
            "matches_file_modified": _matches(file_date, value),
        }
    return comparison


def _matches(file_date: datetime, embedded_value: str) -> "bool | None":
    """True when an ExifTool date string equals the filesystem timestamp.

    Timezone offsets are stripped before comparison: both sides are local
    wall-clock times, so comparing wall clocks is the meaningful check.
    Returns None when the embedded value cannot be parsed.
    """
    parsed = _parse_embedded(embedded_value)
    if parsed is None:
        return None
    # Embedded EXIF/XMP/QuickTime dates only carry whole seconds; filesystem
    # mtimes have sub-second precision. Compare whole-second wall clocks
    # (Android v2 does the same with withNano(0)) so a freshly fixed file
    # reports "match" instead of a permanent fractional-second mismatch.
    #
    # ExifTool's ``<FileModifyDate`` copy rounds the fractional second to the
    # nearest whole second when writing EXIF, whereas Python's stat-derived
    # FileInfo truncates it (same reason core.processor._values_equivalent
    # allows a 1s tolerance). Accept the rounded-up second too so a file the
    # app just fixed never reports a false "mismatch".
    floor_second = file_date.replace(tzinfo=None, microsecond=0)
    embedded = parsed.replace(tzinfo=None)
    if embedded == floor_second:
        return True
    return bool(file_date.microsecond) and embedded == floor_second + timedelta(seconds=1)


def _parse_embedded(value: str):
    for fmt in _EMBEDDED_DATE_FORMATS:
        try:
            return datetime.strptime(value, fmt)
        except ValueError:
            continue
    return None


def format_utc_offset(delta) -> str:
    """Format a timedelta as an EXIF offset string like '+06:00'."""
    total = int(delta.total_seconds()) if delta is not None else 0
    sign = "+" if total >= 0 else "-"
    total = abs(total)
    return f"{sign}{total // 3600:02d}:{(total % 3600) // 60:02d}"


def offset_text_for_datetime(dt) -> str:
    """Timezone offset text matching a date value written to EXIF.

    Naive datetimes are local wall clocks, so they get the OS timezone
    offset active at that moment. Aware datetimes keep their own offset
    (the wall clock is written unchanged, mirroring ExifTool).
    """
    if dt.tzinfo is not None:
        return format_utc_offset(dt.utcoffset())
    try:
        offset = dt.astimezone().utcoffset()
    except (OSError, OverflowError, ValueError):
        offset = datetime.now().astimezone().utcoffset()
    return format_utc_offset(offset)