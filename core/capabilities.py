"""Per-format tag writability (Phase A follow-up).

Some canonical timestamp fields have no home in certain containers, so no
engine can store them there. Verified empirically against ExifTool 13.64
on real files: PNG and JPEG accept DateTimeOriginal, CreateDate, and
ModifyDate but silently drop MediaCreateDate (a QuickTime-family tag) —
exiftool exits 0 without writing it. HEIC behaves the same way (ExifTool
drops MediaCreateDate on HEIF containers). MP4/MOV accept all four fields.

Unknown formats are treated as fully writable, so behaviour never
regresses for formats we have not measured. This table describes formats,
not engines: both engines obey the same facts.

Pure logic only — no UI imports.
"""

from core.metadata import TIMESTAMP_FIELDS

# Tags that cannot be written per file extension; missing key = all writable.
UNWRITABLE_TAGS = {
    ".png": {"MediaCreateDate"},
    ".jpg": {"MediaCreateDate"},
    ".jpeg": {"MediaCreateDate"},
    ".heic": {"MediaCreateDate"},
    ".heif": {"MediaCreateDate"},
}


def writable_timestamp_tags(extension: str) -> set[str]:
    """Return the canonical date fields this format can actually store."""
    return set(TIMESTAMP_FIELDS) - UNWRITABLE_TAGS.get(
        (extension or "").lower(), set()
    )


def format_label(extension: str) -> str:
    """Human-readable format name for messages, e.g. '.png' -> 'PNG'."""
    return (extension or "").lstrip(".").upper() or "UNKNOWN"