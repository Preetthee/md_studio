"""Metadata preview panel (docked right of the Explorer list).

Filesystem values render instantly from FileInfo; embedded values are read
on a worker thread and posted back through a queue. Only this class's UI
thread touches widgets. Mismatched timestamps are highlighted in yellow —
the core problem MD Studio exists to solve. The separate Metadata Viewer
page was removed; this panel is the single place timestamps are compared.
"""

import queue
import threading

import customtkinter as ctk

from config import PALETTE
from core.metadata import read_metadata, get_timestamp_fields, compare_timestamps
from ui.file_browser import format_size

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
        row_pady = 0 if self.compact else 1
        group_pady = (8, 1) if self.compact else (12, 2)

        card = ctk.CTkFrame(self, fg_color=PALETTE["card"], corner_radius=10)
        card.pack(fill="both", expand=True)

        header = ctk.CTkFrame(card, fg_color="transparent")
        header.pack(fill="x", padx=16, pady=(12, 6))

        self.title_label = ctk.CTkLabel(
            header, text="Metadata Preview",
            font=("Segoe UI", 14, "bold"), text_color=PALETTE["text"], anchor="w",
        )
        self.title_label.pack(side="left")

        self.badge_label = ctk.CTkLabel(
            header, text="No file selected",
            text_color=PALETTE["accent"], font=("Segoe UI", 11, "bold"),
        )
        self.badge_label.pack(side="right")

        self._add_group_label(card, "FILESYSTEM", group_pady)
        self._add_row(card, "file_name", "File name", row_pady)
        self._add_row(card, "file_size", "File size", row_pady)
        self._add_row(card, "file_modified", "File Modified", row_pady)
        self._add_row(card, "file_created", "File Created", row_pady)

        self._add_group_label(card, "EMBEDDED METADATA", group_pady)
        for field in EMBEDDED_ORDER:
            self._add_row(card, field, field, row_pady)

        self.hint_label = None
        if not self.compact:
            self.hint_label = ctk.CTkLabel(
                card,
                text="Select a file in File Explorer to inspect its metadata.",
                text_color=PALETTE["text_muted"],
            )
            self.hint_label.pack(pady=(4, 14))

    def _add_group_label(self, parent, text, pady):
        label = ctk.CTkLabel(
            parent, text=text, text_color=PALETTE["text_muted"],
            font=("Segoe UI", 10, "bold"), anchor="w",
        )
        label.pack(fill="x", padx=16, pady=pady)

    def _add_row(self, parent, key, label_text, row_pady):
        row = ctk.CTkFrame(parent, fg_color="transparent", corner_radius=6)
        row.pack(fill="x", padx=10, pady=row_pady)

        name = ctk.CTkLabel(
            row, text=label_text, text_color=PALETTE["text_muted"],
            anchor="w", font=("Segoe UI", 12),
        )
        name.pack(side="left", padx=6, pady=5)

        value = ctk.CTkLabel(
            row, text="\u2014", anchor="e",
            text_color=PALETTE["text"], font=("Segoe UI", 12),
        )
        value.pack(side="right", padx=6, pady=5)

        self.value_labels[key] = value
        self.row_frames[key] = row

    # --- public API -----------------------------------------------------------

    def show_file(self, file_info):
        """Fill filesystem columns instantly and start the embedded read."""
        self.current_file = file_info
        self.title_label.configure(text=file_info.name)
        self.badge_label.configure(text="Selected file")
        if self.hint_label is not None:
            self.hint_label.pack_forget()

        self._set_value("file_name", file_info.name)
        self._set_value("file_size", format_size(file_info.size_bytes))
        self._set_value(
            "file_modified", file_info.file_modify_date.strftime("%Y-%m-%d %H:%M:%S")
        )
        self._set_value(
            "file_created", file_info.file_create_date.strftime("%Y-%m-%d %H:%M:%S")
        )

        for field in EMBEDDED_ORDER:
            self._set_value(field, "\u2026")

        self.load_metadata(file_info)

    def load_metadata(self, file_info):
        """Read embedded metadata on a worker thread; results arrive via queue."""
        worker = threading.Thread(
            target=self._read_worker, args=(file_info,), daemon=True
        )
        worker.start()
        if not self._polling:
            self._polling = True
            self._poll_queue()

    def clear(self):
        """Reset every field (used when the selection is cleared)."""
        self.current_file = None
        self.title_label.configure(text="Metadata Preview")
        self.badge_label.configure(text="No file selected")
        for key in self.value_labels:
            self._set_value(key, "\u2014")
        if self.hint_label is not None:
            self.hint_label.pack(pady=(4, 14))

    # --- worker and queue ------------------------------------------------------

    def _read_worker(self, file_info):
        """Runs off the UI thread: read, interpret, compare, hand off."""
        meta = read_metadata(self.engine, file_info.path)
        timestamps = get_timestamp_fields(meta)
        comparison = compare_timestamps(file_info, timestamps)
        self.update_queue.put((file_info.path, comparison))

    def _poll_queue(self):
        """Runs on the UI thread: apply fresh results, drop stale ones."""
        try:
            path, comparison = self.update_queue.get_nowait()
        except queue.Empty:
            # Nothing ready yet; check again shortly (unless closing down).
            if self.winfo_exists():
                self.after(120, self._poll_queue)
            return

        if self.current_file is not None and path == self.current_file.path:
            self._apply_comparison(comparison)

        self._poll_queue()

    def _apply_comparison(self, comparison):
        for field in EMBEDDED_ORDER:
            entry = comparison.get(field, {})
            value = entry.get("value")
            matches = entry.get("matches_file_modified")

            if value is None:
                self._set_value(field, "\u2014")
                self.row_frames[field].configure(fg_color="transparent")
                continue

            if matches is False:
                # Differs from the filesystem date: highlight the row.
                self._set_value(field, value, color=PALETTE["yellow"])
                self.row_frames[field].configure(fg_color=PALETTE["warn_bg"])
            else:
                self._set_value(field, value)
                self.row_frames[field].configure(fg_color="transparent")

    def _set_value(self, key, text, color=None):
        self.value_labels[key].configure(
            text=text, text_color=color or PALETTE["text"]
        )