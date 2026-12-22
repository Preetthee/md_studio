"""Metadata engine interface (Phase A).

All engine work — reading media timestamps and writing them back — goes
through a MetadataEngine. UI and core processing modules depend only on
this contract, never on a concrete engine, so the ExifTool and pure-Python
implementations are interchangeable at runtime (selected in Settings).

Pure logic only — no UI imports.
"""

import abc
from dataclasses import dataclass


@dataclass(frozen=True)
class ExecResult:
    """Outcome of one engine execute/write operation."""

    returncode: int
    stdout: str
    stderr: str

    @property
    def ok(self) -> bool:
        return self.returncode == 0


class MetadataEngine(abc.ABC):
    """Contract every metadata engine implements.

    Concrete engines set `name` (the machine key stored in settings, e.g.
    "exiftool") and `label` (the human-readable name shown in the UI).
    """

    name: str = "abstract"
    label: str = "Metadata engine"

    @abc.abstractmethod
    def is_available(self) -> bool:
        """True when the engine can operate on this machine."""

    @abc.abstractmethod
    def get_version(self) -> str:
        """Short version/identity string for display."""

    @abc.abstractmethod
    def read_metadata_json(self, path) -> dict:
        """Return metadata for one file as a dict; {} on any failure.

        Never raises into callers: unreadable files and missing engines
        both yield an empty dict.
        """

    def read_metadata_json_many(self, paths) -> list[dict]:
        """Return one metadata dict per input path, aligned by position.

        The default loops the single-file read. CLI-driven engines can
        override this to batch many files into one process invocation,
        which is dramatically cheaper when a job touches thousands of
        files (one ExifTool startup instead of one per file). Never
        raises: unreadable files yield {}.
        """
        return [self.read_metadata_json(path) for path in paths]

    def check_for_update(self) -> dict:
        """Compare against an upstream release.

        Engines without an upstream release keep this "no update available"
        shape so callers never have to branch on engine type. Returns a
        dict with keys: local_version, latest_version, error, up_to_date.
        """
        return {
            "local_version": self.get_version(),
            "latest_version": None,
            "error": None,
            "up_to_date": None,
        }

    def update_executable(self) -> dict:
        """Apply an upstream update (in-app), then report the outcome.

        Engines without an in-app update path return ok=False with an
        explanatory message so callers never have to branch on engine type.
        Returns a dict with keys: ok, message, version.
        """
        return {
            "ok": False,
            "message": f"{self.label} does not support in-app updates.",
            "version": None,
        }

    def execute_command(self, args: list[str], timeout: int = 30) -> ExecResult:
        """Apply engine-specific arguments to files and capture results.

        CLI-driven engines (ExifTool) override this; pure-Python engines
        implement their own write path and leave this unused.
        """
        raise NotImplementedError(
            f"{self.label} does not support execute_command()"
        )