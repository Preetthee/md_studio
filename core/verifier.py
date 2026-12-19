"""Verify written metadata by re-reading it (Milestone 7).

Pure logic only — no UI imports. After a batch applies a plan, the file is
read again and each destination tag is compared against its intended new
value. Comparison reuses the processor's date-aware equivalence check so
ExifTool's sub-second rounding never produces a false mismatch.
"""

from dataclasses import dataclass, field

from core.metadata import get_timestamp_fields, read_metadata
from core.processor import PlannedChange, _values_equivalent


@dataclass(frozen=True)
class FieldVerification:
    """Result of comparing one destination tag after a write."""

    tag: str
    expected: "str | None"
    actual: "str | None"

    @property
    def matched(self) -> bool:
        return _values_equivalent(self.actual, self.expected)


@dataclass
class VerificationResult:
    """All per-tag verification outcomes for one file."""

    path: str
    fields: list[FieldVerification] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return bool(self.fields) and all(f.matched for f in self.fields)

    @property
    def mismatches(self) -> list[FieldVerification]:
        return [f for f in self.fields if not f.matched]


def verify_file(exiftool, path, plan) -> VerificationResult:
    """Re-read `path` and check every planned destination took its new value.

    Never raises: an unreadable file yields fields with actual=None, which
    simply fail to match.
    """
    timestamps = get_timestamp_fields(read_metadata(exiftool, path))
    result = VerificationResult(path=str(path))
    for change in plan.changes:
        result.fields.append(
            FieldVerification(
                tag=change.tag,
                expected=change.new_value,
                actual=timestamps.get(change.tag),
            )
        )
    return result


def compare_before_after(before: dict, after: dict) -> dict:
    """Compare two normalized timestamp dicts (core.metadata shape).

    Returns {tag: {"before": str|None, "after": str|None, "changed": bool}}
    for every canonical field. `changed` uses the same rounding-tolerant
    equivalence as plan building, so a same-instant rewrite reads as
    unchanged.
    """
    comparison = {}
    for tag in get_timestamp_fields({}).keys():
        old = before.get(tag) if isinstance(before, dict) else None
        new = after.get(tag) if isinstance(after, dict) else None
        comparison[tag] = {
            "before": old,
            "after": new,
            "changed": not _values_equivalent(old, new),
        }
    return comparison