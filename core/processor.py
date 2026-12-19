"""Build and validate metadata modification plans (Milestone 5).

Pure logic only — no UI imports. A plan describes old -> new values for
each destination tag *without touching the file*; execution of plans
arrives with the batch engine (Milestone 6).
"""

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from core.metadata import TIMESTAMP_FIELDS, get_timestamp_fields, read_metadata

# Source option representing the filesystem timestamp instead of an
# embedded tag. ExifTool accepts "-FileModifyDate<Tag" natively.
FILE_MODIFY_SOURCE = "FileModifyDate (filesystem)"

# Maps UI source labels to the bare exiftool tag names they imply.
_SOURCE_TAG_NAMES = {FILE_MODIFY_SOURCE: "FileModifyDate"}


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
        return self.old_value != self.new_value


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


def build_exiftool_args(source_tag: str, destinations, path) -> list[str]:
    """Build the exiftool arguments that would apply this plan.

    Example: ["-FileModifyDate<DateTimeOriginal", "-overwrite_original",
    "C:/media/clip.mp4"]. Used by the dry-run display now and by the
    batch engine (M6) later.
    """
    args = [f"-{_exiftool_tag(source_tag)}<{dest}" for dest in destinations]
    args += ["-overwrite_original", str(path)]
    return args


def build_plan(file_info, timestamps: dict, source_tag: str, destinations) -> FilePlan:
    """Compute old -> new values for each destination without writing.

    `timestamps` is the normalized embedded-field dict from
    core.metadata.get_timestamp_fields. `source_tag` is either
    FILE_MODIFY_SOURCE (filesystem timestamp) or an embedded field name.
    """
    if source_tag == FILE_MODIFY_SOURCE:
        source_value: "str | None" = file_info.file_modify_date.strftime(
            _EXIFTOOL_DATE_FORMAT
        )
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


def execute_dry_run(exiftool, file_info, source_tag: str, destinations) -> FilePlan:
    """Re-read the file from disk and build its plan. Nothing is written.

    Re-reading (instead of reusing cached timestamps) makes the dry run
    reflect the file's true current state.
    """
    timestamps = get_timestamp_fields(read_metadata(exiftool, file_info.path))
    return build_plan(file_info, timestamps, source_tag, destinations)