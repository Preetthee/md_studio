"""Settings page (Phase 8, extended in Phase A).

Persistent preferences: appearance theme, Explorer recursive-scan default,
the metadata engine choice, and backup-before-write. Changes are saved
immediately via utils.settings; theme and engine changes are also applied
live through the callbacks the main window provides.

Restyle: Material 3 Expressive section labels, tonal cards with 22px
corners, pill buttons for the theme choice and switches for toggles, in the
same language as the Kotlin v2 SettingsScreen.
"""

import customtkinter as ctk

from config import APP_NAME, PALETTE, apply_theme
from core.engines import ENGINE_LABELS, ENGINE_NAMES, create_engine
from ui.theme import (
    RADIUS_LG,
    button,
    card,
    divider,
    icon_disc,
    label,
    option_menu,
    overline,
    switch,
)
from utils import logger, telemetry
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
        try:
            self.settings = load_settings()
        except Exception as exc:
            telemetry.capture_exception(exc)
            logger.error("Could not load settings: %s", exc)
            self.settings = {
                "appearance": "dark", "recursive_scan": False,
                "metadata_engine": "exiftool", "backup_before_write": True,
            }
        self._build()

    def _build(self):
        scroll = ctk.CTkScrollableFrame(
            self, fg_color="transparent",
            scrollbar_button_color=PALETTE["outline"],
            scrollbar_button_hover_color=PALETTE["primary"],
        )
        scroll.pack(fill="both", expand=True)
        content = scroll

        # --- appearance ---------------------------------------------------
        overline(content, "Appearance").pack(anchor="w", padx=4,
                                             pady=(2, 6))
        appearance_card = card(content, corner_radius=RADIUS_LG)
        appearance_card.pack(fill="x", pady=(0, 14))

        row = ctk.CTkFrame(appearance_card, fg_color="transparent")
        row.pack(fill="x", padx=16, pady=12)
        label(row, "Theme", size=12, color=PALETTE["text"], anchor="w"
              ).pack(side="left")

        toggle = ctk.CTkFrame(row, fg_color="transparent")
        toggle.pack(side="right")
        current = self.settings.get("appearance", "dark")
        self.theme_dark_button = button(
            toggle, "Dark", kind="tonal", height=38, width=88,
            command=lambda: self._on_theme("dark"),
        )
        self.theme_dark_button.pack(side="left", padx=(0, 6))
        self.theme_light_button = button(
            toggle, "Light", kind="tonal", height=38, width=88,
            command=lambda: self._on_theme("light"),
        )
        self.theme_light_button.pack(side="left")
        self._style_theme_buttons(current)

        # --- scanning & backup -------------------------------------------
        overline(content, "Scanning & backup").pack(anchor="w", padx=4,
                                                    pady=(0, 6))
        scan_card = card(content, corner_radius=RADIUS_LG)
        scan_card.pack(fill="x", pady=(0, 14))

        self.recursive_var = ctk.BooleanVar(
            value=bool(self.settings.get("recursive_scan", False)))
        self.recursive_check = self._switch_row(
            scan_card, "Scan subfolders by default",
            "The File Explorer includes subfolders after a scan.",
            self.recursive_var, self._on_recursive, first=True,
        )

        divider(scan_card).pack(fill="x", padx=16)

        self.backup_var = ctk.BooleanVar(
            value=bool(self.settings.get("backup_before_write", True)))
        self.backup_check = self._switch_row(
            scan_card, "Create a .bak backup before the first modification",
            "One copy per file, made once. Large videos cost that much "
            "extra disk space - disable if space is tight.",
            self.backup_var, self._on_backup,
        )

        # --- metadata engine ---------------------------------------------
        overline(content, "Metadata engine").pack(anchor="w", padx=4,
                                                  pady=(0, 6))
        engine_card = card(content, corner_radius=RADIUS_LG)
        engine_card.pack(fill="x", pady=(0, 14))

        engine_row = ctk.CTkFrame(engine_card, fg_color="transparent")
        engine_row.pack(fill="x", padx=16, pady=(12, 4))
        label(engine_row, "Engine", size=12, color=PALETTE["text"],
              anchor="w").pack(side="left")

        self.engine_menu = option_menu(
            engine_row,
            values=[ENGINE_LABELS[name] for name in ENGINE_NAMES],
            command=self._on_engine,
            width=190,
        )
        self.engine_menu.set(
            ENGINE_LABELS.get(self.settings.get("metadata_engine", "exiftool"),
                              ENGINE_NAMES[0])
        )
        self.engine_menu.pack(side="right")

        label(
            engine_card,
            "Reads and writes the timestamps inside your media files.",
            size=10, color=PALETTE["text_muted"], anchor="w",
            justify="left",
        ).pack(fill="x", padx=16, pady=(0, 12))

        # --- about --------------------------------------------------------
        overline(content, "About").pack(anchor="w", padx=4, pady=(0, 6))
        info_card = card(content, corner_radius=RADIUS_LG)
        info_card.pack(fill="x", pady=(0, 8))

        info_row = ctk.CTkFrame(info_card, fg_color="transparent")
        info_row.pack(fill="x", padx=16, pady=(12, 10))

        icon_disc(
            info_row, "logo", PALETTE["on_primary"], size=40,
            bg_key="primary", icon_size=22, fallback="\u25a6",
        ).pack(side="left", padx=(0, 12))

        info_text = ctk.CTkFrame(info_row, fg_color="transparent")
        info_text.pack(side="left", fill="x", expand=True)
        label(info_text, APP_NAME, size=13, weight="bold",
              color=PALETTE["text"], anchor="w").pack(anchor="w")

        engine_label, version = self._engine_info()
        label(
            info_text, f"{engine_label} {version}".strip(),
            size=10, color=PALETTE["text_muted"], anchor="w",
        ).pack(anchor="w", pady=(1, 0))

        label(
            info_card,
            "MD Studio fixes the dates photo apps show by writing filesystem "
            "dates into your media's embedded date tags. Fixes are backed up "
            "as .bak siblings first and can be restored from the Explorer.",
            size=10, color=PALETTE["text_muted"], anchor="w", justify="left",
        ).pack(fill="x", padx=16, pady=(0, 12))

    def _engine_info(self):
        try:
            engine = create_engine(
                self.settings.get("metadata_engine", "exiftool"))
            version = engine.get_version() if engine.is_available() else "not found"
            return engine.label, version
        except Exception as exc:
            telemetry.capture_exception(exc)
            logger.error("Could not inspect metadata engine: %s", exc)
            return "Metadata engine", "unavailable"

    def _switch_row(self, parent, title, subtitle, variable, command,
                    first=False):
        row = ctk.CTkFrame(parent, fg_color="transparent")
        row.pack(fill="x", padx=16, pady=(12 if first else 10, 12))
        control = switch(row, text="", variable=variable, command=command)
        control.pack(side="right", anchor="n")
        text_col = ctk.CTkFrame(row, fg_color="transparent")
        text_col.pack(side="left", fill="x", expand=True, padx=(0, 12))
        label(text_col, title, size=12, color=PALETTE["text"],
              anchor="w", justify="left").pack(anchor="w")
        if subtitle:
            label(text_col, subtitle, size=10,
                  color=PALETTE["text_muted"], anchor="w",
                  justify="left").pack(anchor="w", pady=(2, 0))
        return control

    def _style_theme_buttons(self, active: str):
        for name, widget in (("dark", self.theme_dark_button),
                             ("light", self.theme_light_button)):
            try:
                if name == active:
                    widget.configure(
                        fg_color=PALETTE["primary"],
                        hover_color=PALETTE["primary_hover"],
                        text_color=PALETTE["on_primary"],
                    )
                else:
                    widget.configure(
                        fg_color=PALETTE["surface_high"],
                        hover_color=PALETTE["surface_highest"],
                        text_color=PALETTE["text"],
                    )
            except Exception:
                pass

    # --- behavior -----------------------------------------------------------

    def _on_theme(self, name):
        if name not in ("dark", "light"):
            return
        try:
            save_settings({"appearance": name})
            self.settings["appearance"] = name
            apply_theme(name)
            logger.info("Theme changed to %s", name)
        except Exception as exc:
            telemetry.capture_exception(exc)
            logger.error("Theme change failed: %s", exc)
            return
        # The callback rebuilds the whole UI, destroying this panel.
        if self.on_theme_change is not None:
            self.on_theme_change()

    def _on_recursive(self):
        try:
            value = bool(self.recursive_var.get())
            save_settings({"recursive_scan": value})
            self.settings["recursive_scan"] = value
            logger.info("Recursive scan default set to %s", value)
        except Exception as exc:
            telemetry.capture_exception(exc)
            logger.error("Recursive setting failed: %s", exc)

    def _on_engine(self, label_text):
        try:
            # The option menu reports labels; map back to the engine key.
            keys = {ENGINE_LABELS[name]: name for name in ENGINE_NAMES}
            name = keys.get(label_text, self.settings["metadata_engine"])
            save_settings({"metadata_engine": name})
            self.settings["metadata_engine"] = name
            logger.info("Metadata engine set to %s", name)
        except Exception as exc:
            telemetry.capture_exception(exc)
            logger.error("Engine setting failed: %s", exc)
            return
        if self.on_engine_change is not None:
            self.on_engine_change()

    def _on_backup(self):
        try:
            value = bool(self.backup_var.get())
            save_settings({"backup_before_write": value})
            self.settings["backup_before_write"] = value
            logger.info("Backup before write set to %s", value)
        except Exception as exc:
            telemetry.capture_exception(exc)
            logger.error("Backup setting failed: %s", exc)
            return
        if self.on_backup_change is not None:
            self.on_backup_change(value)

    def sync_backup(self, value: bool):
        """Apply a backup change made on another page (no recursion)."""
        try:
            self.backup_var.set(bool(value))
            self.settings["backup_before_write"] = bool(value)
        except Exception:
            pass
