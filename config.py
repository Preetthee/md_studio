"""Central configuration for MetaStudio.

Single source of truth for colors, navigation, icons, and supported media
types. UI code must source these from this module instead of hardcoding them.
"""

from pathlib import Path

APP_NAME = "MetaStudio"

# --- Icon assets -----------------------------------------------------------
# Bundled PNGs converted from the owner's SVG pack by scripts/convert_icons.py.
ASSETS_DIR = Path(__file__).resolve().parent / "assets" / "icons"

ICON_FILES = {
    "logo": "logo.png",
    "dashboard": "dashboard.png",
    "explorer": "explorer.png",
    "viewer": "viewer.png",
    "editor": "editor.png",
    "monitor": "monitor.png",
    "history": "history.png",
    "settings": "settings.png",
    "image": "image.png",
    "video": "video.png",
    "file": "file.png",
}

ICONS = {name: str(ASSETS_DIR / filename) for name, filename in ICON_FILES.items()}

# --- Color palette (matches the approved mockup) --------------------------
PALETTE = {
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

# --- Navigation ------------------------------------------------------------
# (key, label) pairs shown in the sidebar, in display order.
NAV_ITEMS = [
    ("dashboard", "Dashboard"),
    ("explorer", "File Explorer"),
    ("viewer", "Metadata Viewer"),
    ("editor", "Metadata Editor"),
    ("monitor", "Monitor"),
    ("history", "History"),
]

# Page shown at startup (matches the mockup).
DEFAULT_PAGE = "explorer"

PAGE_TITLES = {
    "dashboard": "Dashboard",
    "explorer": "File Explorer",
    "viewer": "Metadata Viewer",
    "editor": "Metadata Editor",
    "monitor": "Processing Monitor",
    "history": "History",
    "settings": "Settings",
}

PAGE_SUBTITLES = {
    "dashboard": "Overview and recent activity.",
    "explorer": "Browse and inspect your media files.",
    "viewer": "Inspect embedded metadata and filesystem dates.",
    "editor": "Configure source and destination tags.",
    "monitor": "Observe active operations.",
    "history": "Review previous processing jobs.",
    "settings": "Configure the application.",
}

NAV_ICONS = {
    "dashboard": "\u25a6",      # ▦
    "explorer": "\U0001f4c1",   # 📁
    "viewer": "\U0001f50d",     # 🔍
    "editor": "\u270e",         # ✎
    "monitor": "\u23f1",        # ⏱
    "history": "\U0001f558",    # 🕘
    "settings": "\u2699",       # ⚙
}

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