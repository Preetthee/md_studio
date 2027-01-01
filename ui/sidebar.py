"""Left navigation drawer (Material 3 Expressive "Charcoal & Amber").

Knows nothing about pages: it reports which nav key was clicked through the
`on_navigate` callback, and the main window decides what that means.
Dependency direction is main_window -> sidebar, never the reverse.

The selected destination is an amber pill (primary / onPrimary), the
Material 3 Expressive navigation-drawer active indicator, with the brand
block above it and Settings pinned to the bottom.
"""

import customtkinter as ctk

from config import APP_NAME, NAV_ITEMS, NAV_ICONS, PALETTE
from ui.theme import (
    animate_color,
    font,
    icon_disc,
    label,
    overline,
)
from utils.icons import load_icon

ICON_SIZE = 18
SIDEBAR_WIDTH = 236


class Sidebar(ctk.CTkFrame):
    """Sidebar with brand, workspace navigation and Settings pinned bottom."""

    def __init__(self, master, on_navigate):
        super().__init__(
            master,
            fg_color=PALETTE["surface_lowest"],
            corner_radius=0,
            width=SIDEBAR_WIDTH,
        )
        self.on_navigate = on_navigate
        self.buttons: dict[str, ctk.CTkButton] = {}
        self.selected_key: "str | None" = None

        # Keep the fixed width even if children request less space.
        self.grid_propagate(False)
        self.pack_propagate(False)

        # Hairline separator against the main column.
        edge = ctk.CTkFrame(self, width=1, fg_color=PALETTE["outline_variant"],
                            corner_radius=0)
        edge.pack(side="right", fill="y")

        self._build_brand()
        self._build_nav()
        self._build_footer()

        self._select(NAV_ITEMS[0][0] if NAV_ITEMS else None)

    # --- construction -------------------------------------------------------

    def _build_brand(self):
        brand = ctk.CTkFrame(self, fg_color="transparent")
        brand.pack(fill="x", padx=16, pady=(20, 18))

        logo = icon_disc(brand, "logo", PALETTE["on_primary"],
                         size=42, bg_key="primary", icon_size=24,
                         fallback="\u25a6")
        logo.pack(side="left")

        text_col = ctk.CTkFrame(brand, fg_color="transparent")
        text_col.pack(side="left", padx=(12, 0))

        label(text_col, APP_NAME, size=17, weight="bold",
              color=PALETTE["text"], anchor="w").pack(anchor="w")
        label(text_col, "Fix wrong photo and\nvideo dates", size=10,
              color=PALETTE["text_muted"], anchor="w", justify="left"
              ).pack(anchor="w", pady=(1, 0))

    def _build_nav(self):
        overline(self, "Workspace").pack(anchor="w", padx=20, pady=(4, 8))

        for key, caption in NAV_ITEMS:
            self.buttons[key] = self._make_button(key, caption)
            self.buttons[key].pack(fill="x", padx=12, pady=3)

    def _build_footer(self):
        footer = ctk.CTkFrame(self, fg_color="transparent")
        footer.pack(side="bottom", fill="x", padx=12, pady=(0, 14))

        divider = ctk.CTkFrame(footer, height=1, corner_radius=0,
                               fg_color=PALETTE["outline_variant"])
        divider.pack(fill="x", padx=8, pady=(0, 10))

        self.settings_button = self._make_button("settings", "Settings")
        self.buttons["settings"] = self.settings_button
        self.settings_button.pack(fill="x")

        label(footer, "Charcoal & Amber", size=9,
              color=PALETTE["text_muted"], anchor="w").pack(
            anchor="w", padx=12, pady=(10, 0))

    def _make_button(self, key: str, caption: str) -> ctk.CTkButton:
        button = ctk.CTkButton(
            self,
            text=caption,
            anchor="w",
            height=44,
            corner_radius=22,
            border_spacing=12,
            fg_color="transparent",
            hover_color=PALETTE["surface_high"],
            text_color=PALETTE["text_muted"],
            font=font(12, "bold"),
            command=lambda k=key: self._on_click(k),
        )
        icon = load_icon(key, PALETTE["text_muted"], ICON_SIZE)
        if icon is not None:
            button.configure(image=icon, compound="left")
        else:
            # Fallback: emoji glyph keeps the UI usable without assets.
            glyph = NAV_ICONS.get(key, "")
            button.configure(text=f"{glyph}  {caption}")
        return button

    # --- behavior -----------------------------------------------------------

    def _on_click(self, key: str) -> None:
        self._select(key)
        if self.on_navigate is not None:
            self.on_navigate(key)

    def _current_fg(self, button) -> "str | None":
        """Best-effort hex read of a button's current fill (for tweening)."""
        if button is None:
            return None
        try:
            value = button.cget("fg_color")
        except Exception:
            return None
        if isinstance(value, (list, tuple)) and value:
            value = value[0]
        if isinstance(value, str) and value.startswith("#"):
            return value
        return None

    def _select(self, key: str) -> None:
        """Highlight the given nav item; safe to call with unknown keys.

        The active pill cross-fades between the old and new destinations so
        page switches feel like the Android navigation drawer, not a jump
        cut. Unknown/unchanged keys are ignored.
        """
        if key == self.selected_key:
            return
        previous_key = self.selected_key

        if previous_key:
            previous = self.buttons.get(previous_key)
            if previous is not None:
                start = self._current_fg(previous) or PALETTE["primary"]
                self._style_button(
                    previous, previous_key, selected=False,
                    animate=True, start_color=start,
                )

        button = self.buttons.get(key or "")
        if button is not None:
            start = self._current_fg(button) or PALETTE["surface_lowest"]
            self._style_button(button, key, selected=True,
                               animate=True, start_color=start)

        self.selected_key = key

    def _style_button(self, button: ctk.CTkButton, key: str,
                      selected: bool, animate: bool = False,
                      start_color: str = None) -> None:
        if selected:
            button.configure(
                hover_color=PALETTE["primary_hover"],
                text_color=PALETTE["on_primary"],
            )
            icon = load_icon(key, PALETTE["on_primary"], ICON_SIZE)
            if icon is not None:
                button.configure(image=icon)
            if animate:
                animate_color(
                    button, "fg_color",
                    start_color or PALETTE["surface_lowest"],
                    PALETTE["primary"], 160,
                )
            else:
                button.configure(fg_color=PALETTE["primary"])
        else:
            button.configure(
                hover_color=PALETTE["surface_high"],
                text_color=PALETTE["text_muted"],
            )
            icon = load_icon(key, PALETTE["text_muted"], ICON_SIZE)
            if icon is not None:
                button.configure(image=icon)
            if animate:
                def finish_deselect(k=key):
                    # Only clear to transparent if the user has not moved
                    # back to this destination while it was fading out.
                    if self.selected_key != k:
                        try:
                            button.configure(fg_color="transparent")
                        except Exception:
                            pass
                animate_color(
                    button, "fg_color",
                    start_color or PALETTE["primary"],
                    PALETTE["surface_lowest"], 160,
                    on_done=finish_deselect,
                )
            else:
                button.configure(fg_color="transparent")
