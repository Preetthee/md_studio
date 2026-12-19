"""Icon loading and runtime tinting.

Base PNGs in assets/icons are stored light (#e6eaf2) with real transparency.
Tinting replaces the RGB channels while keeping the alpha channel, so one
asset serves every state (muted, accent, warning, ...). Results are cached:
the same name/color/size triple is built once per process.

Tk interpreter binding: plain CTkImage creates its Tk photos without a
master, so they land on tkinter's default root - the FIRST window ever
created. A later window then raises "image ... does not exist" because its
own interpreter never saw those photos. MainWindow calls bind_tk() before
building widgets, and _BoundCTkImage below creates photos on that explicit
interpreter instead. The cache is keyed per interpreter so images never
leak across windows.
"""

from pathlib import Path

import customtkinter as ctk

from config import ICONS

# Tk interpreter that new icon photos are bound to (set by MainWindow).
_bound_tk = None

# Cache of built icons, keyed by (interpreter, name, color, size).
_icon_cache: dict = {}


def bind_tk(window) -> None:
    """Bind icon photos to `window`'s Tk interpreter. Call before building."""
    global _bound_tk
    _bound_tk = window


def unbind_tk(window) -> None:
    """Clear the binding if it belongs to `window` (call from destroy()).

    Without this, icons built after the window dies would target a dead
    interpreter and raise "application has been destroyed". Entries cached
    for that interpreter are dropped so nothing stale can be reused.
    """
    global _bound_tk
    if _bound_tk is window:
        _bound_tk = None
    for key in [k for k in _icon_cache if k[0] is window]:
        del _icon_cache[key]


def _scaled_photo_image(cache: dict, pil_image, scaled_size: tuple):
    """Create (or fetch) a PhotoImage at `scaled_size`, on the bound interpreter."""
    if scaled_size in cache:
        return cache[scaled_size]

    from PIL import ImageTk

    resized = pil_image.resize(scaled_size)
    if _bound_tk is not None:
        photo = ImageTk.PhotoImage(resized, master=_bound_tk.tk)
    else:
        photo = ImageTk.PhotoImage(resized)
    cache[scaled_size] = photo
    return photo


class _BoundCTkImage(ctk.CTkImage):
    """CTkImage whose Tk photos target the interpreter bound via bind_tk()."""

    def _get_scaled_light_photo_image(self, scaled_size):
        return _scaled_photo_image(
            self._scaled_light_photo_images, self._light_image, scaled_size
        )

    def _get_scaled_dark_photo_image(self, scaled_size):
        return _scaled_photo_image(
            self._scaled_dark_photo_images, self._dark_image, scaled_size
        )


def load_icon(name: str, color: str, size: int):
    """Return a CTkImage for `name` tinted to `color`, or None if missing.

    Cached per (interpreter, name, color, size): each cached image belongs
    to exactly one Tk interpreter, so it is never reused across windows.
    Callers should fall back to a text glyph when None is returned, so a
    missing asset degrades gracefully instead of crashing the UI. Returns
    None when Pillow is not installed, for the same reason.
    """
    key = (_bound_tk, name, color, size)
    cached = _icon_cache.get(key)
    if cached is not None:
        return cached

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
    image = _BoundCTkImage(light_image=tinted, dark_image=tinted, size=(size, size))
    _icon_cache[key] = image
    return image


def clear_icon_cache():
    """Drop every cached icon.

    Called when a window is created or rebuilt: cached CTkImages carry Tk
    photos tied to one interpreter, and widgets are rebuilt immediately
    after, so dropping them is safe and cheap.
    """
    _icon_cache.clear()