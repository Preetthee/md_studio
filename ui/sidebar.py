"""Left navigation sidebar.

Knows nothing about pages: it reports which nav key was clicked through the
`on_navigate` callback, and the main window decides what that means.
Dependency direction is main_window -> sidebar, never the reverse.
"""

import customtkinter as ctk

from config import NAV_ITEMS, NAV_ICONS, PALETTE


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
            button = ctk.CTkButton(
                self,
                text=f"{NAV_ICONS.get(key, '')}  {caption}",
                anchor="w",
                fg_color="transparent",
                hover_color=PALETTE["card"],
                text_color=PALETTE["text"],
                corner_radius=8,
                height=36,
                font=("Segoe UI", 12),
                command=lambda k=key: self._on_click(k),
            )
            button.pack(fill="x", padx=10, pady=2)
            self.buttons[key] = button

        # Settings is pinned to the bottom, separated from the nav list.
        self.settings_button = ctk.CTkButton(
            self,
            text=f"{NAV_ICONS['settings']}  Settings",
            anchor="w",
            fg_color="transparent",
            hover_color=PALETTE["card"],
            text_color=PALETTE["text_muted"],
            corner_radius=8,
            height=36,
            font=("Segoe UI", 12),
            command=lambda: self._on_click("settings"),
        )
        self.settings_button.pack(side="bottom", fill="x", padx=10, pady=12)

    def _on_click(self, key: str) -> None:
        self._select(key)
        if self.on_navigate is not None:
            self.on_navigate(key)

    def _select(self, key: str) -> None:
        """Highlight the given nav item; safe to call with unknown keys."""
        previous = self.buttons.get(self.selected_key or "")
        if previous is not None:
            previous.configure(
                fg_color="transparent", text_color=PALETTE["text"]
            )

        button = self.buttons.get(key)
        if button is not None:
            button.configure(
                fg_color=PALETTE["card"], text_color=PALETTE["accent"]
            )

        self.selected_key = key