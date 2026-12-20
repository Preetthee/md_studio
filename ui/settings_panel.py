"""Settings page (Phase 8, extended in Phase A).

Persistent preferences: appearance theme, Explorer recursive-scan default,
the metadata engine choice, and backup-before-write. Changes are saved
immediately via utils.settings; theme and engine changes are also applied
live through the callbacks the main window provides.
"""

import customtkinter as ctk

from config import PALETTE, apply_theme
from core.engines import ENGINE_LABELS, ENGINE_NAMES, create_engine
from utils import logger
from utils.settings import load_settings, save_settings


class SettingsPanel(ctk.CTkFrame):
    """User preferences with instant persistence."""

    def __init__(self, master, on_theme_change=None, on_engine_change=None,
                 on_backup_change=None):
        super().__init__(master, fg_color="transparent")
        self.on_theme_change = on_theme_change
        self.on_engine_change = on_engine_change
        # Called with the new backup value so the Monitor page stays in sync.
        self.on_backup_change = on_backup_change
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

        engine_card = ctk.CTkFrame(self, fg_color=PALETTE["card"], corner_radius=10)
        engine_card.pack(fill="x", pady=(0, 12))

        ctk.CTkLabel(
            engine_card, text="Metadata Engine", text_color=PALETTE["text"],
            font=("Segoe UI", 12),
        ).pack(anchor="w", padx=14, pady=(12, 4))

        ctk.CTkLabel(
            engine_card,
            text="Reads and writes the timestamps inside your media files.",
            text_color=PALETTE["text_muted"],
            font=("Segoe UI", 10),
        ).pack(anchor="w", padx=14, pady=(0, 6))

        # Dropdown shows labels; the callback maps them back to engine keys.
        self.engine_menu = ctk.CTkOptionMenu(
            engine_card,
            values=[ENGINE_LABELS[name] for name in ENGINE_NAMES],
            command=self._on_engine,
            width=160,
            fg_color=PALETTE["border"],
            button_color=PALETTE["border"],
            button_hover_color=PALETTE["accent"],
            text_color=PALETTE["text"],
            dropdown_fg_color=PALETTE["card"],
            dropdown_hover_color=PALETTE["border"],
        )
        self.engine_menu.set(ENGINE_LABELS[self.settings["metadata_engine"]])
        self.engine_menu.pack(anchor="w", padx=14, pady=(0, 12))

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

        backup_card = ctk.CTkFrame(self, fg_color=PALETTE["card"], corner_radius=10)
        backup_card.pack(fill="x", pady=(0, 12))

        ctk.CTkLabel(
            backup_card, text="Batch Processing", text_color=PALETTE["text"],
            font=("Segoe UI", 12),
        ).pack(anchor="w", padx=14, pady=(12, 4))

        self.backup_var = ctk.BooleanVar(value=self.settings["backup_before_write"])
        self.backup_check = ctk.CTkCheckBox(
            backup_card,
            text="Create a .bak backup before the first modification",
            variable=self.backup_var,
            command=self._on_backup,
            fg_color=PALETTE["accent"],
            text_color=PALETTE["text_muted"],
        )
        self.backup_check.pack(anchor="w", padx=14)

        ctk.CTkLabel(
            backup_card,
            text="One copy per file, made once. Large videos cost that much\n"
                 "extra disk space — disable if space is tight.",
            text_color=PALETTE["text_muted"],
            font=("Segoe UI", 10),
            justify="left",
        ).pack(anchor="w", padx=14, pady=(4, 12))

        info_card = ctk.CTkFrame(self, fg_color=PALETTE["card"], corner_radius=10)
        info_card.pack(fill="x")

        from config import APP_NAME

        engine = create_engine(self.settings["metadata_engine"])
        version = engine.get_version() if engine.is_available() else "not found"
        ctk.CTkLabel(
            info_card,
            text=f"{APP_NAME}  |  {engine.label} {version}",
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

    def _on_engine(self, label):
        # The option menu reports labels; map back to the engine key.
        keys = {ENGINE_LABELS[name]: name for name in ENGINE_NAMES}
        name = keys.get(label, self.settings["metadata_engine"])
        save_settings({"metadata_engine": name})
        self.settings["metadata_engine"] = name
        logger.info("Metadata engine set to %s", name)
        if self.on_engine_change is not None:
            self.on_engine_change()

    def _on_backup(self):
        value = bool(self.backup_var.get())
        save_settings({"backup_before_write": value})
        self.settings["backup_before_write"] = value
        logger.info("Backup before write set to %s", value)
        if self.on_backup_change is not None:
            self.on_backup_change(value)

    def sync_backup(self, value: bool):
        """Apply a backup change made on another page (no recursion)."""
        self.backup_var.set(bool(value))
        self.settings["backup_before_write"] = bool(value)