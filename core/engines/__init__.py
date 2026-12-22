"""Metadata engines (Phase A): the engine seam.

`create_engine(name)` is the single factory used by the UI; core processing
receives engine instances through constructor injection and never imports a
concrete engine. New engines are added by implementing MetadataEngine and
registering them here (see the dual-engine plan: ExifTool stays the default
until the pure-Python engine is proven).
"""

from config import IS_ANDROID
from core.engines.base import ExecResult, MetadataEngine
from core.engines.exiftool_engine import ExifToolEngine
from core.engines.python_engine import PythonEngine

# Machine names of the engines available in this build, in Settings order.
ENGINE_NAMES = ("exiftool", "python")

# Human-readable labels shown in the UI, keyed by machine name.
ENGINE_LABELS = {
    "exiftool": "ExifTool",
    "python": "Python (built-in)",
}

# Engine used when no explicit choice is made (Phase F): ExifTool on desktops,
# the built-in engine on Android, where no ExifTool/Perl binary ships in the
# APK. Stored settings still win when present and valid.
DEFAULT_ENGINE = "python" if IS_ANDROID else "exiftool"


def create_engine(name: "str | None" = None) -> MetadataEngine:
    """Build the engine registered under `name`.

    `None` (or omitting the argument) selects DEFAULT_ENGINE for this
    platform. Raises ValueError for unknown names so a corrupt settings.json
    can never silently select the wrong engine (load_settings guards this).
    """
    if name is None:
        name = DEFAULT_ENGINE
    if name == "exiftool":
        return ExifToolEngine()
    if name == "python":
        return PythonEngine()
    raise ValueError(f"Unknown metadata engine: {name!r}")


__all__ = [
    "ExecResult",
    "MetadataEngine",
    "ExifToolEngine",
    "PythonEngine",
    "ENGINE_NAMES",
    "ENGINE_LABELS",
    "DEFAULT_ENGINE",
    "create_engine",
]