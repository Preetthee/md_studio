"""ExifTool metadata engine (Phase A).

The original ExifTool integration, moved verbatim from core/exiftool.py
behind the MetadataEngine interface. Behavior is unchanged: bundled
tools/exiftool.exe is preferred, with a system-wide exiftool on PATH as
fallback, plus the upstream version check used by the header badge.
"""

import json
import re
import shutil
import subprocess
import urllib.error
import urllib.request

from config import APP_DIR

from core.engines.base import ExecResult, MetadataEngine

LATEST_VERSION_URL = "https://exiftool.org/"


class ExifToolEngine(MetadataEngine):
    """Metadata engine backed by the ExifTool executable."""

    name = "exiftool"
    label = "ExifTool"

    def __init__(self):
        # Bundled copy first (works when frozen by PyInstaller), then PATH.
        local_exiftool = APP_DIR / "tools" / "exiftool.exe"

        self.executable = None

        # Prefer the bundled copy, but only if it actually runs.
        if local_exiftool.exists() and self._runs(local_exiftool):
            self.executable = str(local_exiftool)
        else:
            # Fall back to a system-wide ExifTool on the PATH.
            system_exiftool = shutil.which("exiftool")
            if system_exiftool:
                self.executable = system_exiftool

    @staticmethod
    def _runs(path):
        """Quickly check whether an executable can run ExifTool."""
        try:
            result = subprocess.run(
                [str(path), "-ver"],
                capture_output=True,
                text=True,
                timeout=5,
            )
            return result.returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            return False

    def is_available(self):
        return self.executable is not None

    def get_version(self):
        if not self.is_available():
            return "ExifTool Not found"

        try:
            result = subprocess.run(
                [self.executable, "-ver"],
                capture_output=True,
                text = True,
                timeout=5
            )

            if result.returncode == 0:
                return result.stdout.strip()

            return "Unable to read version"
        except Exception as error:
            return str(error)

    def get_latest_version(self):
        """Fetch the newest ExifTool version from the official website.

        Returns a (version, error) tuple. On success, error is None.
        On failure, version is None and error explains what happened.
        """
        try:
            request = urllib.request.Request(
                LATEST_VERSION_URL,
                headers={"User-Agent": "MD Studio"},
            )
            with urllib.request.urlopen(request, timeout=10) as response:
                html = response.read().decode("utf-8", errors="replace")
        except (urllib.error.URLError, OSError) as error:
            return None, str(error)

        # The download links look like: Image-ExifTool-13.69.tar.gz
        match = re.search(r"Image-ExifTool-(\d+(?:\.\d+)+)", html)
        if match:
            return match.group(1), None

        return None, "Could not find a version number on the ExifTool website"

    @staticmethod
    def _version_key(version):
        """Turn a version string like '13.64' into a comparable tuple."""
        return tuple(int(part) for part in version.split("."))

    def check_for_update(self):
        """Compare the local ExifTool version with the latest release.

        Returns a dict with keys:
            local_version, latest_version, error, up_to_date.
        up_to_date is True, False, or None when it cannot be determined.
        """
        local = self.get_version()
        latest, error = self.get_latest_version()

        result = {
            "local_version": local,
            "latest_version": latest,
            "error": error,
            "up_to_date": None,
        }

        # Only compare when both sides look like real version numbers.
        if latest and re.fullmatch(r"\d+(\.\d+)*", local or ""):
            result["up_to_date"] = (
                self._version_key(local) >= self._version_key(latest)
            )

        return result

    def execute_command(self, args: list[str], timeout: int = 30) -> ExecResult:
        """Run ExifTool with the given arguments and capture every stream.

        Never raises for expected failures (missing ExifTool, bad file,
        timeout); the ExecResult fields describe what happened.
        """
        if not self.is_available():
            return ExecResult(returncode=-1, stdout="", stderr="ExifTool not found")

        try:
            result = subprocess.run(
                [self.executable, *args],
                capture_output=True,
                text=True,
                timeout=timeout,
            )
            return ExecResult(
                returncode=result.returncode,
                stdout=result.stdout or "",
                stderr=result.stderr or "",
            )
        except subprocess.TimeoutExpired as error:
            stdout = error.stdout if isinstance(error.stdout, str) else ""
            return ExecResult(
                returncode=-1,
                stdout=stdout,
                stderr=f"ExifTool timed out after {timeout}s",
            )
        except OSError as error:
            return ExecResult(returncode=-1, stdout="", stderr=str(error))

    def read_metadata_json(self, path) -> dict:
        """Return metadata for one file as a dict, or {} on any failure.

        Uses -json so output is machine-readable. Callers never have to
        handle exceptions or check exit codes here.
        """
        result = self.execute_command(["-json", str(path)])
        if not result.ok or not result.stdout.strip():
            return {}
        try:
            data = json.loads(result.stdout)
        except json.JSONDecodeError:
            return {}
        if isinstance(data, list):
            return data[0] if data else {}
        return data if isinstance(data, dict) else {}