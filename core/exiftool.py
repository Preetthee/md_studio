import subprocess
import shutil
from pathlib import Path

class ExifTool:
    def __init__(self):
        project_root = Path(__file__).resolve().parent.parent

        local_exiftool = project_root / "tools" / "exiftool.exe"

        if local_exiftool.exists():
            self.executablle = str(local_exiftool)
        else:
            self.executablle = shutil.which("exiftool")

    def is_available(self):
        return self.executablle is not None

    def get_version(self):
        if not self.is_available():
            return "ExifTool Not found"

        try:
            result = subprocess.run(
                [self.executablle, "-ver"],
                capture_output=True,
                text = True,
                timeout=5
            )

            if result.returncode == 0:
                return result.stdout.strip()

            return "Unable to read version"
        except Exception as error:
            return str(error)