"""Settings page (Phase 8).

Persistent preferences: appearance theme and the Explorer recursive-scan
default. Changes are saved immediately via utils.settings and, for the
theme, applied by mutating the shared palette and asking the main window
to rebuild the UI.
"""

import customtkinter as ctk

from config import PALETTE, apply_theme
from utils import logger
from utils.settings import load_settings, save_settings


class SettingsPanel(ctk.CTkFrame):
    """User preferences with instant persistence."""

    def __init__(self, master, on_theme_change=None):
        super().__init__(master, fg_color="transparent")
        self.on_theme_change = on_theme_change
        self.settings = load_settings()
        self._build()

    def _build(self):
        card = ctk.CTkFrame(self, fg_color=PALETTE["card"], corner_radius=10)
        card.pack(fill="x", pady=(0, 12))

        ctk.CTkLabel(
            card, text="Appearance", text_color=PALETTE["text"],
            font=("Segoe UI", 12),
        ).pack(anchor="w", padx=14, pady=(12, 4))

        self.theme_menu = ctk.CTkOptionMenu(
            card,
            values=["dark", "light"],
            command=self._on_theme,
            width=160,
            fg_color=PALETTE["border"],
            button_color=PALETTE["border"],
            button_hover_color=PALETTE["accent"],
            text_color=PALETTE["text"],
            dropdown_fg_color=PALETTE["card"],
            dropdown_hover_color=PALETTE["border"],
        )
        self.theme_menu.set(self.settings["appearance"])
        self.theme_menu.pack(anchor="w", padx=14, pady=(0, 12))

        recursive_card = ctk.CTkFrame(self, fg_color=PALETTE["card"], corner_radius=10)
        recursive_card.pack(fill="x", pady=(0, 12))

        ctk.CTkLabel(
            recursive_card, text="File Explorer", text_color=PALETTE["text"],
            font=("Segoe UI", 12),
        ).pack(anchor="w", padx=14, pady=(12, 4))

        self.recursive_var = ctk.BooleanVar(value=self.settings["recursive_scan"])
        self.recursive_check = ctk.CTkCheckBox(
            recursive_card,
            text="Scan subfolders by default",
            variable=self.recursive_var,
            command=self._on_recursive,
            fg_color=PALETTE["accent"],
            text_color=PALETTE["text_muted"],
        )
        self.recursive_check.pack(anchor="w", padx=14, pady=(0, 12))

        info_card = ctk.CTkFrame(self, fg_color=PALETTE["card"], corner_radius=10)
        info_card.pack(fill="x")

        from config import APP_NAME
        from core.exiftool import ExifTool

        exiftool = ExifTool()
        version = exiftool.get_version() if exiftool.is_available() else "not found"
        ctk.CTkLabel(
            info_card,
            text=f"{APP_NAME}  |  ExifTool {version}",
            text_color=PALETTE["text_muted"],
            font=("Segoe UI", 11),
        ).pack(anchor="w", padx=14, pady=12)

    # --- behavior -----------------------------------------------------------

    def _on_theme(self, name):
        if name not in ("dark", "light"):
            return
        save_settings({"appearance": name})
        self.settings["appearance"] = name
        apply_theme(name)
        logger.info("Theme changed to %s", name)
        if self.on_theme_change is not None:
            self.on_theme_change()

    def _on_recursive(self):
        value = bool(self.recursive_var.get())
        save_settings({"recursive_scan": value})
        self.settings["recursive_scan"] = value
        logger.info("Recursive scan default set to %s", value)