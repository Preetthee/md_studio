"""Metadata preview panel (docked right of the Explorer list).

Filesystem values render instantly from FileInfo; embedded values are read
on a worker thread and posted back through a queue. Only this class's UI
thread touches widgets. Mismatched timestamps are highlighted in amber/yellow
on a warm row tint - the core problem MD Studio exists to solve. The separate
Metadata Viewer page was removed; this panel is the single place timestamps
are compared.

Restyle: Material 3 Expressive card with amber overlines, a tonal status
pill and rounded mismatch rows. Worker and queue errors are reported to
Sentry and degrade to a readable "Read failed" pill instead of crashing.
"""

import queue
import threading

import customtkinter as ctk

from config import PALETTE
from core.metadata import read_metadata, get_timestamp_fields, compare_timestamps
from ui.file_browser import format_size
from ui.theme import (
    RADIUS_LG,
    RADIUS_SM,
    card,
    font,
    mix,
    overline,
    safe_format_dt,
)
from utils import logger, telemetry

# Display order of the embedded timestamp rows.
EMBEDDED_ORDER = ("MediaCreateDate", "DateTimeOriginal", "CreateDate", "ModifyDate")


class MetadataPanel(ctk.CTkFrame):
    """Side-by-side view of filesystem and embedded timestamps."""

    def __init__(self, master, engine, compact: bool = False):
        super().__init__(master, fg_color="transparent")
        self.engine = engine
        self.compact = compact

        self.update_queue = queue.Queue()
        self.current_file = None
        self._polling = False

        self.value_labels: dict[str, ctk.CTkLabel] = {}
        self.row_frames: dict[str, ctk.CTkFrame] = {}

        self._build()

    # --- construction -------------------------------------------------------

    def _build(self):
        row_pady = 1 if self.compact else 2

        outer = card(self, corner_radius=RADIUS_LG)
        outer.pack(fill="both", expand=True)

        header = ctk.CTkFrame(outer, fg_color="transparent")
        header.pack(fill="x", padx=16, pady=(14, 8))

        title_col = ctk.CTkFrame(header, fg_color="transparent")
        title_col.pack(side="left", fill="x", expand=True)

        overline(title_col, "Metadata Preview").pack(anchor="w")
        self.title_label = ctk.CTkLabel(
            title_col, text="No file selected",
            font=font(13, "bold"), text_color=PALETTE["text"], anchor="w",
        )
        self.title_label.pack(anchor="w", pady=(2, 0))

        self.badge_label = ctk.CTkLabel(
            header, text="No file selected",
            text_color=PALETTE["text_muted"],
            fg_color=mix(PALETTE["text_muted"], PALETTE["surface_low"], 0.14),
            corner_radius=13, height=26, padx=10,
            font=font(10, "bold"),
        )
        self.badge_label.pack(side="right", anchor="n")

        self._add_group_label(outer, "Filesystem", (8, 2))
        self._add_row(outer, "file_name", "File name", row_pady)
        self._add_row(outer, "file_size", "File size", row_pady)
        self._add_row(outer, "file_modified", "File Modified", row_pady)
        self._add_row(outer, "file_created", "File Created", row_pady)

        self._add_group_label(outer, "Embedded metadata", (10, 2))
        for field in EMBEDDED_ORDER:
            self._add_row(outer, field, field, row_pady)

        self.hint_label = None
        if not self.compact:
            self.hint_label = ctk.CTkLabel(
                outer,
                text="Select a file in File Explorer to inspect its metadata.",
                text_color=PALETTE["text_muted"], font=font(11),
            )
            self.hint_label.pack(pady=(6, 14))

    def _add_group_label(self, parent, text, pady):
        label = overline(parent, text)
        label.pack(fill="x", padx=16, pady=pady)

    def _add_row(self, parent, key, label_text, row_pady):
        row = ctk.CTkFrame(
            parent, fg_color="transparent", corner_radius=RADIUS_SM,
            border_width=0,
        )
        row.pack(fill="x", padx=10, pady=row_pady)

        name = ctk.CTkLabel(
            row, text=label_text, text_color=PALETTE["text_muted"],
            anchor="w", font=font(11),
        )
        name.pack(side="left", padx=8, pady=6)

        value = ctk.CTkLabel(
            row, text="\u2014", anchor="e",
            text_color=PALETTE["text"], font=font(11, "bold"),
        )
        value.pack(side="right", padx=8, pady=6)

        self.value_labels[key] = value
        self.row_frames[key] = row

    def _set_badge(self, text: str, color: str):
        try:
            self.badge_label.configure(
                text=text,
                text_color=color,
                fg_color=mix(color, PALETTE["surface_low"], 0.16),
            )
        except Exception:
            pass

    # --- public API -----------------------------------------------------------

    def show_file(self, file_info):
        """Fill filesystem columns instantly and start the embedded read."""
        self.current_file = file_info
        try:
            self.title_label.configure(text=file_info.name)
        except Exception:
            pass
        self._set_badge("Selected file", PALETTE["primary"])
        if self.hint_label is not None:
            self.hint_label.pack_forget()

        self._set_value("file_name", file_info.name)
        self._set_value("file_size", format_size(file_info.size_bytes))
        self._set_value(
            "file_modified",
            safe_format_dt(file_info.file_modify_date),
        )
        self._set_value(
            "file_created",
            safe_format_dt(file_info.file_create_date),
        )

        for field in EMBEDDED_ORDER:
            self._set_value(field, "\u2026")
            self._reset_row(field)

        self.load_metadata(file_info)

    def load_metadata(self, file_info):
        """Read embedded metadata on a worker thread; results arrive via queue."""
        try:
            worker = threading.Thread(
                target=self._read_worker, args=(file_info,), daemon=True
            )
            worker.start()
        except Exception as exc:
            telemetry.capture_exception(exc)
            logger.error("Could not start metadata worker: %s", exc)
            for field in EMBEDDED_ORDER:
                self._set_value(field, "\u2014")
                self._reset_row(field)
            self._set_badge("Read failed", PALETTE["red"])
            return
        if not self._polling:
            self._polling = True
            try:
                self._poll_queue()
            except Exception:
                self._polling = False

    def clear(self):
        """Reset every field (used when the selection is cleared)."""
        self.current_file = None
        try:
            self.title_label.configure(text="No file selected")
        except Exception:
            pass
        self._set_badge("No file selected", PALETTE["text_muted"])
        for key in self.value_labels:
            self._set_value(key, "\u2014")
            self._reset_row(key)
        if self.hint_label is not None:
            self.hint_label.pack(pady=(6, 14))

    # --- worker and queue ------------------------------------------------------

    def _read_worker(self, file_info):
        """Runs off the UI thread: read, interpret, compare, hand off."""
        try:
            meta = read_metadata(self.engine, file_info.path)
            timestamps = get_timestamp_fields(meta)
            comparison = compare_timestamps(file_info, timestamps)
        except Exception as exc:
            telemetry.capture_exception(exc)
            logger.error("Metadata read failed for %s: %s",
                         getattr(file_info, "path", "?"), exc)
            comparison = {"__error__": True}
        self.update_queue.put((file_info.path, comparison))

    def _poll_queue(self):
        """Runs on the UI thread: apply fresh results, drop stale ones."""
        while True:
            try:
                path, comparison = self.update_queue.get_nowait()
            except queue.Empty:
                break
            except Exception:
                break
            try:
                if (self.current_file is not None
                        and path == self.current_file.path):
                    if comparison.get("__error__"):
                        for field in EMBEDDED_ORDER:
                            self._set_value(field, "\u2014")
                            self._reset_row(field)
                        self._set_badge("Read failed", PALETTE["red"])
                    else:
                        self._apply_comparison(comparison)
            except Exception as exc:
                telemetry.capture_exception(exc)
                logger.error("Could not display metadata: %s", exc)

        try:
            if self.winfo_exists():
                self.after(120, self._poll_queue)
            else:
                self._polling = False
        except Exception:
            self._polling = False

    def _reset_row(self, key: str):
        row = self.row_frames.get(key)
        if row is not None:
            try:
                row.configure(fg_color="transparent")
            except Exception:
                pass

    def _apply_comparison(self, comparison):
        if not isinstance(comparison, dict):
            comparison = {}
        found = 0
        mismatches = 0
        for field in EMBEDDED_ORDER:
            entry = comparison.get(field, {}) or {}
            if not isinstance(entry, dict):
                entry = {}
            value = entry.get("value")
            matches = entry.get("matches_file_modified")

            if value is None:
                self._set_value(field, "\u2014")
                self._reset_row(field)
                continue

            found += 1
            if matches is False:
                mismatches += 1
                # Differs from the filesystem date: highlight the row.
                self._set_value(field, value, color=PALETTE["yellow"])
                row = self.row_frames.get(field)
                if row is not None:
                    try:
                        row.configure(fg_color=PALETTE["warn_bg"])
                    except Exception:
                        pass
            elif matches is True:
                self._set_value(field, value, color=PALETTE["green"])
                self._reset_row(field)
            else:
                self._set_value(field, value)
                self._reset_row(field)

        if mismatches:
            self._set_badge(
                f"{mismatches} mismatch{'es' if mismatches != 1 else ''}",
                PALETTE["yellow"],
            )
        elif found:
            self._set_badge("In sync", PALETTE["green"])
        else:
            self._set_badge("No embedded dates", PALETTE["text_muted"])

    def _set_value(self, key, text, color=None):
        label = self.value_labels.get(key)
        if label is None:
            return
        try:
            label.configure(text=text, text_color=color or PALETTE["text"])
        except Exception:
            pass
