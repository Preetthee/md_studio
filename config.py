"""Central configuration for MD Studio.

Single source of truth for colors, navigation, icons, and supported media
types. UI code must source these from this module instead of hardcoding them.

Themes: PALETTE is one shared dict that apply_theme() mutates in place, so
every module holding a reference sees the change; widgets pick up the new
colors when the UI is rebuilt (MainWindow._rebuild_ui).

Packaging: APP_DIR is the directory holding bundled resources (assets,
tools) and DATA_DIR is where user data (settings, logs) lives. On Windows
both point at the project root in development and at the executable
location when frozen by PyInstaller; on macOS DATA_DIR is the user's
Application Support folder (see _data_dir).
"""

import os
import sys
from pathlib import Path

APP_NAME = "MD Studio"

# True when running inside the Android APK built by python-for-android
# (Phase F). p4a sets ANDROID_ARGUMENT for every app launch, so this is the
# reliable runtime marker; desktop launches never see it. Shared logic uses
# it to pick platform defaults (e.g. the built-in metadata engine, which has
# no ExifTool/Perl binary to lean on inside an APK).
IS_ANDROID = "ANDROID_ARGUMENT" in os.environ

# --- Error reporting (Sentry) ------------------------------------------------
# A Sentry DSN is a public client key (not a secret): it only says where the
# SDK sends crash reports. It is baked in so the Android APK can report
# crashes without any environment setup; SENTRY_DSN overrides it (an empty
# value disables telemetry). See utils/telemetry.py for the setup.
SENTRY_DSN = os.environ.get(
    "SENTRY_DSN",
    "https://76592c3b05b3bcd22065dd928768adfc@o4512673035714560.ingest.us.sentry.io/4512673208729600",
)


def _project_root() -> Path:
    return Path(__file__).resolve().parent


def _resource_dir() -> Path:
    """Directory containing bundled assets/tools (PyInstaller-aware)."""
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", _project_root()))
    return _project_root()


def _dir_writable(path: Path) -> bool:
    """True when `path` (creating it if needed) accepts a write probe."""
    probe = path / f".md_studio_probe_{os.getpid()}"
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe.write_text("", encoding="utf-8")
        probe.unlink()
        return True
    except OSError:
        return False


def _data_dir() -> Path:
    """Directory for user-writable data: settings.json and logs/.

    Windows keeps the historical behavior: the project root in development
    and the executable's directory when frozen — but a frozen install under
    Program Files is not writable without elevation, so when the exe dir
    fails a write probe the data falls back to %LOCALAPPDATA%\\MD Studio
    (per-user, always writable). macOS moves to the user's Application
    Support folder so a frozen .app never writes inside its own (potentially
    read-only or shared) bundle. Other Unix-like platforms use an XDG-style
    config directory when frozen.
    """
    if sys.platform == "win32":
        if getattr(sys, "frozen", False):
            exe_dir = Path(sys.executable).resolve().parent
            if _dir_writable(exe_dir):
                return exe_dir
            local = os.environ.get("LOCALAPPDATA") or str(Path.home())
            return Path(local) / APP_NAME
        return _project_root()
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / APP_NAME
    if getattr(sys, "frozen", False):
        base = os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
        return Path(base) / "md_studio"
    return _project_root()


APP_DIR = _resource_dir()
DATA_DIR = _data_dir()

# --- Icon assets -----------------------------------------------------------
# Bundled PNGs converted from Preetthee's SVG pack by scripts/convert_icons.py.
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
# Dark theme: "Charcoal & Amber" (Preetthee-approved, C4), extended for the
# Material 3 Expressive desktop redesign to carry the same tonal roles as
# android/.../ui/theme/Theme.kt. Neutral charcoal greys keep photo colors
# unbiased; amber is the single accent, in the spirit of DaVinci Resolve.
# The light theme mirrors the same semantic roles with adjusted contrast.
# Keys are identical in both palettes; the first block keeps the historical
# names used across the codebase, the second adds the Material 3 tokens.
DARK_PALETTE = {
    # Historical semantic names (kept so existing panels keep working).
    "bg": "#17181c",           # window background (surface)
    "sidebar": "#101114",      # sidebar background (surfaceContainerLowest)
    "card": "#212228",         # panel/card background (surfaceContainerLow)
    "border": "#32343d",       # subtle borders and dividers (outlineVariant)
    "accent": "#f0a500",       # primary amber accent
    "accent_hover": "#cf8e00", # darker amber for hover states
    "on_accent": "#161719",    # text drawn on top of the accent
    "text": "#e8e8ea",         # primary text
    "text_muted": "#9497a0",   # secondary text
    "green": "#43d17c",
    "yellow": "#f5c542",
    "red": "#ef6a5f",
    "warn_bg": "#3a3014",      # row highlight for timestamp mismatches
    # Material 3 Expressive tonal tokens (mirror Theme.kt DarkColors).
    "surface": "#17181c",
    "surface_lowest": "#101114",
    "surface_low": "#212228",
    "surface_high": "#272931",
    "surface_highest": "#2f313a",
    "outline": "#3c3e49",
    "outline_variant": "#32343d",
    "primary": "#f0a500",
    "on_primary": "#161719",
    "primary_hover": "#cf8e00",
    "primary_container": "#4a3500",
    "on_primary_container": "#ffdf9e",
    "secondary": "#d8c39a",
    "on_secondary": "#2c2110",
    "secondary_container": "#3a3014",
    "on_secondary_container": "#ffe2a6",
    "tertiary": "#43d17c",
    "on_tertiary": "#07210f",
    "tertiary_container": "#17452a",
    "on_tertiary_container": "#b6f2cd",
    "error": "#ef6a5f",
    "on_error": "#2b0a07",
    "error_container": "#5c1f1a",
    "on_error_container": "#ffdad5",
    "warn_border": "#6b561f",
}

LIGHT_PALETTE = {
    "bg": "#f7f5f1",
    "sidebar": "#e9e5de",
    "card": "#ffffff",
    "border": "#d8d2c9",
    "accent": "#b45309",
    "accent_hover": "#92400e",
    "on_accent": "#ffffff",
    "text": "#26211c",
    "text_muted": "#6d6459",
    "green": "#15803d",
    "yellow": "#a16207",
    "red": "#b91c1c",
    "warn_bg": "#fdf3d0",
    # Material 3 Expressive tonal tokens (mirror Theme.kt LightColors).
    "surface": "#f7f5f1",
    "surface_lowest": "#ffffff",
    "surface_low": "#ffffff",
    "surface_high": "#f0ece4",
    "surface_highest": "#e9e5de",
    "outline": "#bcb4a8",
    "outline_variant": "#d8d2c9",
    "primary": "#b45309",
    "on_primary": "#ffffff",
    "primary_hover": "#92400e",
    "primary_container": "#fbe3b5",
    "on_primary_container": "#3a2500",
    "secondary": "#6d5a3a",
    "on_secondary": "#ffffff",
    "secondary_container": "#efe3ce",
    "on_secondary_container": "#2a1e0b",
    "tertiary": "#15803d",
    "on_tertiary": "#ffffff",
    "tertiary_container": "#cdefd7",
    "on_tertiary_container": "#073018",
    "error": "#b91c1c",
    "on_error": "#ffffff",
    "error_container": "#fee2e2",
    "on_error_container": "#450a0a",
    "warn_border": "#e2c56b",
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
    ("monitor", "Metadata Editor"),
    ("history", "History"),
]

# Page shown at startup (matches the mockup).
DEFAULT_PAGE = "explorer"

PAGE_TITLES = {
    "dashboard": "Dashboard",
    "explorer": "File Explorer",
    "monitor": "Metadata Editor",
    "history": "History",
    "settings": "Settings",
}

PAGE_SUBTITLES = {
    "dashboard": "Overview and recent activity.",
    "explorer": "Browse and inspect your media files.",
    "monitor": "Configure source and destination tags, then batch-process files.",
    "history": "Review previous processing jobs.",
    "settings": "Configure the application.",
}

NAV_ICONS = {
    "dashboard": "\u25a6",      # ▦
    "explorer": "\U0001f4c1",   # 📁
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
    ".jpg", ".jpeg", ".png", ".heic", ".heif", ".bmp",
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