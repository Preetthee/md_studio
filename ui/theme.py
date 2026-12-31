"""Material 3 Expressive design tokens and widget factories.

Mirrors the look of the Kotlin v2 Android app (the "Charcoal & Amber" theme
in android/.../ui/theme/Theme.kt) on the CustomTkinter desktop app: tonal
surfaces, 22px card corners, pill buttons and chips, bold display titles and
amber overline section labels.

Every factory reads the live config.PALETTE at call time, so the existing
rebuild-on-theme-change flow (MainWindow._rebuild_ui) picks up the light or
dark tokens automatically.
"""

import customtkinter as ctk

from config import PALETTE
from utils.icons import load_icon

# Typography ------------------------------------------------------------------
FONT_FAMILY = "Segoe UI"
MONO_FAMILY = "Consolas"

# Corner radii (Kotlin MdShapes: 8 / 12 / 18 / 24 / 32dp, pills = 50%).
RADIUS_XS = 8
RADIUS_SM = 12
RADIUS_MD = 18
RADIUS_LG = 22
RADIUS_XL = 28

# Spacing rhythm.
SPACE_XS = 4
SPACE_SM = 8
SPACE_MD = 12
SPACE_LG = 16
SPACE_XL = 20


def font(size: int = 12, weight: str = "normal", family: str = None):
    """Tk font tuple; accepts 'bold'/'normal' (+ 'semibold' alias)."""
    if weight == "semibold":
        weight = "bold"
    return (family or FONT_FAMILY, size, weight)


def mono(size: int = 10, weight: str = "normal"):
    return (MONO_FAMILY, size, weight)


# Color helpers ---------------------------------------------------------------
def _parse(color: str):
    color = color.lstrip("#")
    return int(color[0:2], 16), int(color[2:4], 16), int(color[4:6], 16)


def mix(color_a: str, color_b: str, amount: float) -> str:
    """Blend hex `color_a` over `color_b` by `amount` (0..1)."""
    try:
        ra, ga, ba = _parse(color_a)
        rb, gb, bb = _parse(color_b)
    except (ValueError, IndexError, AttributeError):
        return color_a
    amount = max(0.0, min(1.0, float(amount)))
    r = round(ra * amount + rb * (1.0 - amount))
    g = round(ga * amount + gb * (1.0 - amount))
    b = round(ba * amount + bb * (1.0 - amount))
    return f"#{r:02x}{g:02x}{b:02x}"


# Widget factories ------------------------------------------------------------
def label(parent, text: str, size: int = 12, weight: str = "normal",
          color: str = None, bg: str = "transparent", **kwargs):
    return ctk.CTkLabel(
        parent,
        text=text,
        text_color=color or PALETTE["text"],
        fg_color=bg,
        font=font(size, weight),
        **kwargs,
    )


def overline(parent, text: str, color: str = None, **kwargs):
    """Small uppercase accent label (Kotlin SectionLabel)."""
    return ctk.CTkLabel(
        parent,
        text=text.upper(),
        text_color=color or PALETTE["primary"],
        font=font(10, "bold"),
        **kwargs,
    )


def card(parent, **kwargs) -> ctk.CTkFrame:
    """Tonal M3 card: surfaceContainerLow with a hairline outline."""
    options = dict(
        fg_color=PALETTE["surface_low"],
        corner_radius=RADIUS_LG,
        border_width=1,
        border_color=PALETTE["outline_variant"],
    )
    options.update(kwargs)
    return ctk.CTkFrame(parent, **options)


def tinted_card(parent, tone: str, **kwargs) -> ctk.CTkFrame:
    """Card filled with a tonal container color (e.g. primary_container)."""
    options = dict(
        fg_color=PALETTE[tone],
        corner_radius=RADIUS_XL,
        border_width=0,
    )
    options.update(kwargs)
    return ctk.CTkFrame(parent, **options)


def button(parent, text: str, command=None, kind: str = "primary",
           height: int = 38, **kwargs) -> ctk.CTkButton:
    """Pill button in the five M3 Expressive roles.

    kind: primary (amber filled), tonal (surface-high), outlined, ghost,
    warn (yellow filled) or danger (error tinted).
    """
    options = dict(
        text=text,
        command=command,
        height=height,
        corner_radius=max(4, height // 2),
        font=font(12, "bold"),
    )
    if kind == "primary":
        options.update(
            fg_color=PALETTE["primary"],
            hover_color=PALETTE["primary_hover"],
            text_color=PALETTE["on_primary"],
        )
    elif kind == "warn":
        options.update(
            fg_color=PALETTE["yellow"],
            hover_color=PALETTE["primary"],
            text_color=PALETTE["on_primary"],
        )
    elif kind == "tonal":
        options.update(
            fg_color=PALETTE["surface_high"],
            hover_color=PALETTE["surface_highest"],
            text_color=PALETTE["text"],
        )
    elif kind == "outlined":
        options.update(
            fg_color="transparent",
            hover_color=PALETTE["surface_high"],
            border_width=1,
            border_color=PALETTE["outline"],
            text_color=PALETTE["text"],
        )
    elif kind == "danger":
        options.update(
            fg_color=mix(PALETTE["error"], PALETTE["surface_low"], 0.14),
            hover_color=mix(PALETTE["error"], PALETTE["surface_low"], 0.26),
            text_color=PALETTE["error"],
        )
    else:  # ghost
        options.update(
            fg_color="transparent",
            hover_color=PALETTE["surface_high"],
            text_color=PALETTE["text_muted"],
        )
    options.update(kwargs)
    return ctk.CTkButton(parent, **options)


def full_width_button(parent, text: str, command=None, kind: str = "primary",
                      height: int = 38, **kwargs) -> ctk.CTkButton:
    """Pill button that fills its parent's width."""
    return button(parent, text, command=command, kind=kind, height=height,
                  **kwargs)


def chip(parent, text: str, color: str, background: str = None,
         **kwargs) -> ctk.CTkLabel:
    """Tinted status pill, like Kotlin StatusChip."""
    bg = background or PALETTE["surface_low"]
    return ctk.CTkLabel(
        parent,
        text=text,
        fg_color=mix(color, bg, 0.16),
        text_color=color,
        corner_radius=13,
        height=26,
        font=font(10, "bold"),
        padx=10,
        **kwargs,
    )


def status_dot(parent, color: str) -> ctk.CTkLabel:
    return ctk.CTkLabel(
        parent, text="\u25cf", text_color=color, font=font(9),
        width=14,
    )


def icon_disc(parent, icon_name: str, color: str = None, size: int = 40,
              bg_key: str = "primary_container", icon_size: int = 20,
              fallback: str = "") -> ctk.CTkLabel:
    """Circular tonal icon badge."""
    color = color or PALETTE["primary"]
    bg = PALETTE.get(bg_key, PALETTE["primary_container"])
    image = load_icon(icon_name, color, icon_size)
    if image is not None:
        return ctk.CTkLabel(
            parent, image=image, text="", width=size, height=size,
            fg_color=bg, corner_radius=size // 2,
        )
    return ctk.CTkLabel(
        parent, text=fallback, width=size, height=size, fg_color=bg,
        corner_radius=size // 2, text_color=color, font=font(icon_size - 4, "bold"),
    )


def option_menu(parent, values, command=None, variable=None,
                width: int = 220, **kwargs) -> ctk.CTkOptionMenu:
    options = dict(
        values=values,
        command=command,
        variable=variable,
        width=width,
        height=38,
        corner_radius=14,
        fg_color=PALETTE["surface_high"],
        button_color=PALETTE["surface_high"],
        button_hover_color=PALETTE["surface_highest"],
        text_color=PALETTE["text"],
        dropdown_fg_color=PALETTE["surface_low"],
        dropdown_hover_color=PALETTE["secondary_container"],
        dropdown_text_color=PALETTE["text"],
        font=font(12),
        dropdown_font=font(12),
    )
    options.update(kwargs)
    return ctk.CTkOptionMenu(parent, **options)


def switch(parent, text: str, variable, command=None, **kwargs) -> ctk.CTkSwitch:
    return ctk.CTkSwitch(
        parent,
        text=text,
        variable=variable,
        command=command,
        onvalue=True,
        offvalue=False,
        fg_color=PALETTE["surface_highest"],
        progress_color=PALETTE["primary"],
        button_color=PALETTE["text"],
        button_hover_color=PALETTE["text"],
        text_color=PALETTE["text"],
        font=font(12),
        **kwargs,
    )


def checkbox(parent, text: str, variable, command=None, **kwargs) -> ctk.CTkCheckBox:
    return ctk.CTkCheckBox(
        parent,
        text=text,
        variable=variable,
        command=command,
        fg_color=PALETTE["primary"],
        hover_color=PALETTE["primary_hover"],
        border_color=PALETTE["outline"],
        border_width=2,
        checkmark_color=PALETTE["on_primary"],
        text_color=PALETTE["text"],
        font=font(11),
        corner_radius=7,
        checkbox_width=22,
        checkbox_height=22,
        **kwargs,
    )


def divider(parent, **kwargs) -> ctk.CTkFrame:
    line = ctk.CTkFrame(parent, height=1, fg_color=PALETTE["outline_variant"],
                        corner_radius=0, **kwargs)
    line.pack_propagate(False)
    return line


def safe_format_dt(value, pattern: str = "%Y-%m-%d %H:%M:%S",
                   default: str = "\u2014") -> str:
    """Format a datetime without ever raising into the UI."""
    try:
        return value.strftime(pattern)
    except (AttributeError, ValueError, OSError):
        return default
