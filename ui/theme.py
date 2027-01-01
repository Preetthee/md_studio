"""Material 3 Expressive design tokens and widget factories.

Mirrors the look of the Kotlin v2 Android app (the "Charcoal & Amber" theme
in android/.../ui/theme/Theme.kt) on the CustomTkinter desktop app: tonal
surfaces, 22px card corners, pill buttons and chips, bold display titles and
amber overline section labels.

Every factory reads the live config.PALETTE at call time, so the existing
rebuild-on-theme-change flow (MainWindow._rebuild_ui) picks up the light or
dark tokens automatically.
"""

import os
import time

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


# Motion / transitions --------------------------------------------------------
# Small, self-cancelling Tk `after` animations. Every helper guards against a
# widget being destroyed mid-transition (theme rebuild, window close) so a
# transition can never raise into a Tk callback. Set
# MD_STUDIO_DISABLE_ANIMATIONS=1 to make transitions snap instantly (useful
# for automated smoke tests and reduced-motion setups).
ANIM_INTERVAL_MS = 16
_ANIM_JOBS: dict = {}


def animations_enabled() -> bool:
    """False when transitions are disabled via the environment."""
    value = os.environ.get("MD_STUDIO_DISABLE_ANIMATIONS", "")
    return value.strip().lower() not in ("1", "true", "yes", "on")


def ease_out_cubic(t: float) -> float:
    """Fast start, gentle settle: the standard M3 expressive easing."""
    t = max(0.0, min(1.0, float(t)))
    return 1.0 - (1.0 - t) ** 3


def cancel_animation(widget, key: str = "default") -> None:
    """Cancel a pending animation on `widget` identified by `key`."""
    if widget is None:
        return
    job_key = (widget, key)
    after_id = _ANIM_JOBS.pop(job_key, None)
    if after_id is None:
        return
    try:
        widget.after_cancel(after_id)
    except Exception:
        pass


def animate(widget, key: str, duration_ms: int, on_frame,
            on_done=None, interval_ms: int = ANIM_INTERVAL_MS,
            easing=ease_out_cubic) -> None:
    """Run `on_frame(eased_progress)` from 0..1 over `duration_ms`.

    Only the latest animation for `(widget, key)` runs; starting a new one
    cancels the previous. Frames stop silently if the widget disappears.
    """
    cancel_animation(widget, key)
    if widget is None:
        return
    try:
        if not widget.winfo_exists():
            return
    except Exception:
        return

    if duration_ms <= 0 or not animations_enabled():
        try:
            on_frame(1.0)
            if on_done is not None:
                on_done()
        except Exception:
            pass
        return

    job_key = (widget, key)
    started = time.perf_counter()
    duration = max(0.001, float(duration_ms) / 1000.0)

    def tick():
        _ANIM_JOBS.pop(job_key, None)
        try:
            if not widget.winfo_exists():
                return
        except Exception:
            return
        raw = min(1.0, (time.perf_counter() - started) / duration)
        try:
            on_frame(easing(raw))
        except Exception:
            # Widget torn down or color invalid: drop this transition only.
            return
        if raw >= 1.0:
            if on_done is not None:
                try:
                    on_done()
                except Exception:
                    pass
            return
        try:
            _ANIM_JOBS[job_key] = widget.after(interval_ms, tick)
        except Exception:
            pass

    try:
        on_frame(easing(0.0))
    except Exception:
        return
    try:
        _ANIM_JOBS[job_key] = widget.after(interval_ms, tick)
    except Exception:
        _ANIM_JOBS.pop(job_key, None)


def animate_number(widget, key: str, start: float, end: float,
                   duration_ms: int, on_value, on_done=None) -> None:
    """Tween a numeric value from `start` to `end` with easing."""
    def frame(progress: float):
        on_value(start + (end - start) * progress)
    animate(widget, key, duration_ms, frame, on_done=on_done)


def animate_color(widget, option: str, start: str, end: str,
                  duration_ms: int = 160, on_done=None) -> None:
    """Tween a widget color option (e.g. fg_color, text_color) by hex blend."""
    def frame(progress: float):
        # mix(a, b, amount) returns b at 0 and a at 1, so pass `end` first:
        # progress 0 must render `start` and progress 1 must land on `end`.
        widget.configure(**{option: mix(end, start, progress)})
    animate(widget, f"color:{option}", duration_ms, frame, on_done=on_done)
