"""Icon loading and runtime tinting.

Base PNGs in assets/icons are stored light (#e6eaf2) with real transparency.
Tinting replaces the RGB channels while keeping the alpha channel, so one
asset serves every state (muted, accent, warning, ...). Results are cached:
the same name/color/size triple is built once per process.
"""

from functools import lru_cache
from pathlib import Path

import customtkinter as ctk

from config import ICONS


@lru_cache(maxsize=64)
def load_icon(name: str, color: str, size: int):
    """Return a CTkImage for `name` tinted to `color`, or None if missing.

    Callers should fall back to a text glyph when None is returned, so a
    missing asset degrades gracefully instead of crashing the UI. Returns
    None when Pillow is not installed, for the same reason.
    """
    path = ICONS.get(name)
    if not path or not Path(path).exists():
        return None

    try:
        from PIL import Image
    except ImportError:
        return None

    base = Image.open(path).convert("RGBA")
    tinted = Image.new("RGBA", base.size, color)
    tinted.putalpha(base.getchannel("A"))
    return ctk.CTkImage(light_image=tinted, dark_image=tinted, size=(size, size))