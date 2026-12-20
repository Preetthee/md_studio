"""Central configuration for MD Studio.

Single source of truth for colors, navigation, icons, and supported media
types. UI code must source these from this module instead of hardcoding them.

Themes: PALETTE is one shared dict that apply_theme() mutates in place, so
every module holding a reference sees the change; widgets pick up the new
colors when the UI is rebuilt (MainWindow._rebuild_ui).

Packaging: APP_DIR is the directory holding bundled resources (assets,
tools) and DATA_DIR is where user data (settings, logs) lives. Both point
at the project root in development and at the executable location when
frozen by PyInstaller.
"""

import sys
from pathlib import Path

APP_NAME = "MD Studio"


def _project_root() -> Path:
    return Path(__file__).resolve().parent


def _resource_dir() -> Path:
    """Directory containing bundled assets/tools (PyInstaller-aware)."""
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", _project_root()))
    return _project_root()


def _data_dir() -> Path:
    """Directory for user-writable data: settings.json and logs/."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return _project_root()


APP_DIR = _resource_dir()
DATA_DIR = _data_dir()

# --- Icon assets -----------------------------------------------------------
# Bundled PNGs converted from the owner's SVG pack by scripts/convert_icons.py.
ASSETS_DIR = APP_DIR / "assets" / "icons"

ICON_FILES = {
    "logo": "logo.png",
    "dashboard": "dashboard.png",
    "explorer": "explorer.png",
    "editor": "editor.png",
    "monitor": "monitor.png",
    "history": "history.png",
    "settings": "settings.png",
    "image": "image.png",
    "video": "video.png",
    "file": "file.png",
}

ICONS = {name: str(ASSETS_DIR / filename) for name, filename in ICON_FILES.items()}

# --- Color palette ---------------------------------------------------------
# Dark theme matches the approved mockup; the light theme mirrors the same
# semantic roles with adjusted contrast. Keys are identical in both.
DARK_PALETTE = {
    "bg": "#0e1420",           # window background
    "sidebar": "#131a28",      # sidebar background
    "card": "#1a2333",         # panel/card background
    "border": "#2a3648",       # subtle borders and dividers
    "accent": "#3b82f6",       # primary blue accent
    "text": "#e6eaf2",         # primary text
    "text_muted": "#8b96a8",   # secondary text
    "green": "#4ade80",
    "yellow": "#facc15",
    "red": "#f87171",
    "warn_bg": "#3a3116",      # row highlight for timestamp mismatches
}

LIGHT_PALETTE = {
    "bg": "#f2f5f9",
    "sidebar": "#e4e9f1",
    "card": "#ffffff",
    "border": "#cbd5e1",
    "accent": "#2563eb",
    "text": "#1a2333",
    "text_muted": "#5a6678",
    "green": "#16a34a",
    "yellow": "#b45309",
    "red": "#dc2626",
    "warn_bg": "#fdf3d0",
}

PALETTES = {"dark": DARK_PALETTE, "light": LIGHT_PALETTE}

# The live palette. Modules import this name and read keys from it; the dict
# object identity is preserved across apply_theme() so those references stay
# valid (widgets must be rebuilt to pick up new colors).
PALETTE = dict(DARK_PALETTE)


def apply_theme(name: str) -> None:
    """Switch the live palette in place. Unknown names keep the current one."""
    palette = PALETTES.get(name)
    if palette is None:
        return
    PALETTE.clear()
    PALETTE.update(palette)

# --- Navigation ------------------------------------------------------------
# (key, label) pairs shown in the sidebar, in display order.
NAV_ITEMS = [
    ("dashboard", "Dashboard"),
    ("explorer", "File Explorer"),
    ("editor", "Metadata Editor"),
    ("monitor", "Monitor"),
    ("history", "History"),
]

# Page shown at startup (matches the mockup).
DEFAULT_PAGE = "explorer"

PAGE_TITLES = {
    "dashboard": "Dashboard",
    "explorer": "File Explorer",
    "editor": "Metadata Editor",
    "monitor": "Processing Monitor",
    "history": "History",
    "settings": "Settings",
}

PAGE_SUBTITLES = {
    "dashboard": "Overview and recent activity.",
    "explorer": "Browse and inspect your media files.",
    "editor": "Configure source and destination tags.",
    "monitor": "Observe active operations.",
    "history": "Review previous processing jobs.",
    "settings": "Configure the application.",
}

NAV_ICONS = {
    "dashboard": "\u25a6",      # ▦
    "explorer": "\U0001f4c1",   # 📁
    "editor": "\u270e",         # ✎
    "monitor": "\u23f1",        # ⏱
    "history": "\U0001f558",    # 🕘
    "settings": "\u2699",       # ⚙
}

# --- Explorer view ----------------------------------------------------------
# The file list can render as a plain list or as a tile grid (Phase C3).
# The chosen mode is a persisted setting (utils/settings.explorer_view).
EXPLORER_VIEWS = ("list", "grid")
EXPLORER_VIEW_DEFAULT = "list"

# --- Media support ---------------------------------------------------------
IMAGE_EXTENSIONS = {
    ".jpg", ".jpeg", ".png", ".heic", ".bmp",
    ".tif", ".tiff", ".webp", ".gif",
}
VIDEO_EXTENSIONS = {
    ".mp4", ".mov", ".mkv", ".avi", ".m4v",
    ".mts", ".m2ts", ".3gp", ".webm",
}

SUPPORTED_EXTENSIONS = IMAGE_EXTENSIONS | VIDEO_EXTENSIONS

MEDIA_ICONS = {
    "image": "\U0001f5bc",   # 🖼
    "video": "\U0001f3ac",   # 🎬
    "other": "\U0001f4c4",   # 📄
}


def kind_for_extension(extension: str) -> str:
    """Return 'image', 'video', or 'other' for a file extension."""
    extension = extension.lower()
    if extension in IMAGE_EXTENSIONS:
        return "image"
    if extension in VIDEO_EXTENSIONS:
        return "video"
    return "other"