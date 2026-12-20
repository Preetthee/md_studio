"""ExifTool metadata engine (Phase A).

The original ExifTool integration, moved verbatim from core/exiftool.py
behind the MetadataEngine interface. Behavior is unchanged: bundled
tools/exiftool.exe is preferred, with a system-wide exiftool on PATH as
fallback, plus the upstream version check used by the header badge.
"""

import io
import json
import re
import shutil
import subprocess
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

from config import APP_DIR, DATA_DIR

from core.engines.base import ExecResult, MetadataEngine

LATEST_VERSION_URL = "https://exiftool.org/"
# SourceForge distributes the Windows build as a zip (the site links to
# exiftool-<version>_64.zip). The 64-bit build matches MD Studio's x64
# Python runtime. The zip is not a single exe: it holds a small launcher
# (exiftool(-k).exe) plus an exiftool_files/ folder with perl.exe, DLLs and
# the ExifTool library. Installation renames the launcher to exiftool.exe
# and keeps exiftool_files/ next to it, which is the layout the launcher
# expects relative to its own path.
EXIFTOOL_ZIP_URL = (
    "https://sourceforge.net/projects/exiftool/files/"
    "exiftool-{version}_64.zip/download"
)


class ExifToolEngine(MetadataEngine):
    """Metadata engine backed by the ExifTool executable."""

    name = "exiftool"
    label = "ExifTool"

    def __init__(self):
        # A previously updated copy (DATA_DIR/tools) wins over the bundled
        # one, so in-app updates persist across restarts and reinstalls.
        override_exiftool = DATA_DIR / "tools" / "exiftool.exe"
        # Then the bundled copy (works when frozen by PyInstaller), then PATH.
        bundled_exiftool = APP_DIR / "tools" / "exiftool.exe"

        self.executable = None

        for candidate in (override_exiftool, bundled_exiftool):
            if candidate.exists() and self._runs(candidate):
                self.executable = str(candidate)
                break

        if self.executable is None:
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

    def update_executable(self) -> dict:
        """Download the official Windows ExifTool and switch to it.

        Fetches the version-specific 64-bit zip from SourceForge and installs
        the full portable layout into DATA_DIR/tools/ (writable even when
        the app is frozen): the launcher renamed to exiftool.exe plus the
        exiftool_files/ folder beside it. Verifies the new copy runs, then
        points this engine at it. The new copy wins on every future startup.
        Never raises: failures return ok=False with a reason.
        """
        latest, error = self.get_latest_version()
        if not latest:
            return {"ok": False,
                    "message": error or "Could not determine the latest version.",
                    "version": None}

        url = EXIFTOOL_ZIP_URL.format(version=latest)
        try:
            request = urllib.request.Request(url, headers={"User-Agent": "MD Studio"})
            with urllib.request.urlopen(request, timeout=120) as response:
                data = response.read()
        except (urllib.error.URLError, OSError) as download_error:
            return {"ok": False, "message": f"Download failed: {download_error}",
                    "version": None}

        if len(data) < 100_000:
            return {"ok": False,
                    "message": "Downloaded archive looks invalid (too small).",
                    "version": None}

        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                members = archive.namelist()

                # The launcher sits at the archive root; perl.exe lives
                # inside exiftool_files/ and must not be mistaken for it.
                exes = [n for n in members if n.lower().endswith(".exe")]
                root_level = [n for n in exes
                              if Path(n).parent.name.lower() != "exiftool_files"]
                launchers = [n for n in root_level
                             if Path(n).name.lower().startswith("exiftool")]
                if not launchers:
                    return {"ok": False,
                            "message": "No ExifTool executable found in the archive.",
                            "version": None}
                launcher = launchers[0]

                root = Path(launcher).parent
                prefix = "" if str(root) in (".", "") else str(root) + "/"
                launcher_bytes = archive.read(launcher)
                files_bytes = {
                    n[len(prefix):]: archive.read(n)
                    for n in members
                    if n.startswith(prefix + "exiftool_files/")
                    and not n.endswith("/")
                }
        except (zipfile.BadZipFile, OSError) as archive_error:
            return {"ok": False, "message": f"Archive error: {archive_error}",
                    "version": None}

        if not files_bytes:
            return {"ok": False,
                    "message": "Archive is missing the exiftool_files folder.",
                    "version": None}

        # Replace any previous install so stale DLLs never mix with new ones.
        target_dir = DATA_DIR / "tools"
        files_dir = target_dir / "exiftool_files"
        try:
            if files_dir.exists():
                shutil.rmtree(files_dir, ignore_errors=True)
            target_dir.mkdir(parents=True, exist_ok=True)
            (target_dir / "exiftool.exe").write_bytes(launcher_bytes)
            for rel, content in files_bytes.items():
                dest = target_dir / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(content)
        except OSError as write_error:
            return {"ok": False, "message": f"Could not save: {write_error}",
                    "version": None}

        target = target_dir / "exiftool.exe"
        if not self._runs(target):
            return {"ok": False,
                    "message": "The downloaded ExifTool does not run.",
                    "version": None}

        self.executable = str(target)
        return {"ok": True,
                "message": f"Updated to ExifTool {self.get_version()}.",
                "version": self.get_version()}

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