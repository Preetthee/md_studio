"""Left navigation sidebar.

Knows nothing about pages: it reports which nav key was clicked through the
`on_navigate` callback, and the main window decides what that means.
Dependency direction is main_window -> sidebar, never the reverse.

Icons come from the bundled PNG pack (utils.icons.load_icon) and are tinted
at runtime: muted for normal items, accent for the selected one. Emoji
glyphs are the fallback when an asset is missing.
"""

import customtkinter as ctk

from config import NAV_ITEMS, NAV_ICONS, PALETTE
from utils.icons import load_icon

ICON_SIZE = 18


class Sidebar(ctk.CTkFrame):
    """Sidebar with workspace navigation and Settings pinned at the bottom."""

    def __init__(self, master, on_navigate):
        super().__init__(
            master,
            fg_color=PALETTE["sidebar"],
            corner_radius=0,
            width=200,
        )
        self.on_navigate = on_navigate
        self.buttons: dict[str, ctk.CTkButton] = {}
        self.selected_key: "str | None" = None

        # Keep the fixed width even if children request less space.
        self.grid_propagate(False)

        heading = ctk.CTkLabel(
            self,
            text="WORKSPACE",
            text_color=PALETTE["text_muted"],
            font=("Segoe UI", 10, "bold"),
        )
        heading.pack(anchor="w", padx=18, pady=(18, 8))

        for key, caption in NAV_ITEMS:
            self.buttons[key] = self._make_button(key, caption)
            self.buttons[key].pack(fill="x", padx=10, pady=2)

        # Settings is pinned to the bottom, separated from the nav list, but
        # registered as a button so selection highlighting stays uniform.
        self.settings_button = self._make_button("settings", "Settings")
        self.buttons["settings"] = self.settings_button
        self.settings_button.pack(side="bottom", fill="x", padx=10, pady=12)

        self._select(NAV_ITEMS[0][0] if NAV_ITEMS else None)

    def _make_button(self, key: str, caption: str) -> ctk.CTkButton:
        button = ctk.CTkButton(
            self,
            text=caption,
            anchor="w",
            fg_color="transparent",
            hover_color=PALETTE["card"],
            text_color=PALETTE["text_muted"],
            corner_radius=8,
            height=36,
            font=("Segoe UI", 12),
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

    def _on_click(self, key: str) -> None:
        self._select(key)
        if self.on_navigate is not None:
            self.on_navigate(key)

    def _select(self, key: str) -> None:
        """Highlight the given nav item; safe to call with unknown keys."""
        if self.selected_key:
            previous = self.buttons.get(self.selected_key)
            if previous is not None:
                self._style_button(previous, self.selected_key, selected=False)

        button = self.buttons.get(key or "")
        if button is not None:
            self._style_button(button, key, selected=True)

        self.selected_key = key

    def _style_button(self, button: ctk.CTkButton, key: str, selected: bool) -> None:
        if selected:
            button.configure(
                fg_color=PALETTE["card"], text_color=PALETTE["accent"]
            )
            icon = load_icon(key, PALETTE["accent"], ICON_SIZE)
            if icon is not None:
                button.configure(image=icon)
        else:
            button.configure(
                fg_color="transparent", text_color=PALETTE["text_muted"]
            )
            icon = load_icon(key, PALETTE["text_muted"], ICON_SIZE)
            if icon is not None:
                button.configure(image=icon)