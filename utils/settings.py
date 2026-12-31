"""Persistent application settings (Phase 8).

Settings live in settings.json next to the app (DATA_DIR from config). The
store always merges loaded values over DEFAULTS, so a missing or corrupt
file simply yields defaults instead of an error. No UI imports.
"""

import json

from config import DATA_DIR, EXPLORER_VIEWS, EXPLORER_VIEW_DEFAULT
from core.engines import DEFAULT_ENGINE, ENGINE_NAMES

SETTINGS_PATH = DATA_DIR / "settings.json"

DEFAULTS = {
    "appearance": "dark",           # "dark" or "light"
    "recursive_scan": False,        # default for the Explorer recursive toggle
    # Engine key; must be in ENGINE_NAMES. Platform default: ExifTool on
    # desktops, the built-in engine on Android (no ExifTool binary in APKs).
    "metadata_engine": DEFAULT_ENGINE,
    "backup_before_write": True,    # one-time .bak copy before first modification
    "explorer_view": EXPLORER_VIEW_DEFAULT,  # Explorer list or tile grid
    "recent_folders": [],           # recently opened folders (most recent first)
}


def load_settings() -> dict:
    """Return merged settings; defaults win over anything invalid."""
    settings = dict(DEFAULTS)
    try:
        data = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            for key in DEFAULTS:
                value = data.get(key)
                if key == "appearance" and value in ("dark", "light"):
                    settings[key] = value
                elif key == "recursive_scan" and isinstance(value, bool):
                    settings[key] = value
                elif key == "metadata_engine" and value in ENGINE_NAMES:
                    settings[key] = value
                elif key == "backup_before_write" and isinstance(value, bool):
                    settings[key] = value
                elif key == "explorer_view" and value in EXPLORER_VIEWS:
                    settings[key] = value
                elif key == "recent_folders" and isinstance(value, list):
                    settings[key] = [str(item) for item in value if isinstance(item, str)]
    except (OSError, json.JSONDecodeError, UnicodeDecodeError, TypeError,
            ValueError):
        pass
    return settings


def save_settings(settings: dict) -> dict:
    """Persist known keys over the current defaults. Returns the stored set."""
    current = load_settings()
    for key in DEFAULTS:
        if key in settings:
            current[key] = settings[key]
    try:
        SETTINGS_PATH.write_text(json.dumps(current, indent=2), encoding="utf-8")
    except (OSError, TypeError, ValueError):
        # Unwritable location: keep running with in-memory values.
        pass
    return current