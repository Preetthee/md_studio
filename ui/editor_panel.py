"""Metadata Editor page (Milestone 5).

Source and destination tag selection, a live old -> new preview,
validation, and a dry run that never writes. The batch engine (M6) will
execute the plans built here.

The single-file metadata read in show_file() is intentionally synchronous:
one JSON read takes tens of milliseconds, and the editor must reflect the
selected file immediately. Long operations stay off the UI thread.
"""

import customtkinter as ctk

from config import PALETTE
from core.capabilities import format_label, writable_timestamp_tags
from core.metadata import TIMESTAMP_FIELDS, get_timestamp_fields, read_metadata
from core.processor import (
    FILE_MODIFY_SOURCE,
    build_exiftool_args,
    build_plan,
    execute_dry_run,
)


class EditorPanel(ctk.CTkFrame):
    """Configure and preview metadata changes for the selected file."""

    def __init__(self, master, engine):
        super().__init__(master, fg_color="transparent")
        self.engine = engine

        self.file_info = None
        self.timestamps: dict = {}

        self.source_var = ctk.StringVar(value=FILE_MODIFY_SOURCE)
        self.dest_vars = {tag: ctk.BooleanVar(value=False) for tag in TIMESTAMP_FIELDS}
        self.dest_checks: dict = {}

        self.source_menu = None
        self.preview_frame = None
        self.result_label = None

        self._build()

    # --- construction -------------------------------------------------------

    def _build(self):
        card = ctk.CTkFrame(self, fg_color=PALETTE["card"], corner_radius=10)
        card.pack(fill="both", expand=True)

        source_row = ctk.CTkFrame(card, fg_color="transparent")
        source_row.pack(fill="x", padx=16, pady=(14, 6))

        ctk.CTkLabel(
            source_row, text="Copy from", text_color=PALETTE["text"],
            font=("Segoe UI", 12),
        ).pack(side="left")

        self.source_menu = ctk.CTkOptionMenu(
            source_row,
            variable=self.source_var,
            values=[FILE_MODIFY_SOURCE],
            command=self._on_selection_changed,
            width=280,
            fg_color=PALETTE["border"],
            button_color=PALETTE["border"],
            button_hover_color=PALETTE["accent"],
            text_color=PALETTE["text"],
            dropdown_fg_color=PALETTE["card"],
            dropdown_hover_color=PALETTE["border"],
        )
        self.source_menu.pack(side="left", padx=12)

        dest_row = ctk.CTkFrame(card, fg_color="transparent")
        dest_row.pack(fill="x", padx=16, pady=(6, 10))

        ctk.CTkLabel(
            dest_row, text="Copy into", text_color=PALETTE["text"],
            font=("Segoe UI", 12),
        ).pack(side="left")

        for tag in TIMESTAMP_FIELDS:
            check = ctk.CTkCheckBox(
                dest_row,
                text=tag,
                variable=self.dest_vars[tag],
                command=self._on_selection_changed,
                fg_color=PALETTE["accent"],
                text_color=PALETTE["text_muted"],
            )
            check.pack(side="left", padx=10)
            self.dest_checks[tag] = check

        self.preview_frame = ctk.CTkFrame(card, fg_color="transparent")
        self.preview_frame.pack(fill="both", expand=True, padx=16, pady=(4, 8))

        actions = ctk.CTkFrame(card, fg_color="transparent")
        actions.pack(fill="x", padx=16, pady=(0, 8))

        ctk.CTkButton(
            actions, text="Validate", width=100, height=32,
            command=self._validate,
            fg_color=PALETTE["border"], hover_color=PALETTE["accent"],
            text_color=PALETTE["text"],
        ).pack(side="left")

        ctk.CTkButton(
            actions, text="Dry run", width=100, height=32,
            command=self._dry_run,
            fg_color=PALETTE["border"], hover_color=PALETTE["accent"],
            text_color=PALETTE["text"],
        ).pack(side="left", padx=8)

        self.result_label = ctk.CTkLabel(
            card, text="", anchor="w", justify="left",
            text_color=PALETTE["text_muted"], font=("Consolas", 11),
        )
        self.result_label.pack(fill="x", padx=16, pady=(0, 14))

    # --- public API -----------------------------------------------------------

    def show_file(self, file_info):
        """Load this file's timestamps and rebuild the editor controls."""
        self.file_info = file_info
        self.timestamps = get_timestamp_fields(
            read_metadata(self.engine, file_info.path)
        )

        # Source options: the filesystem timestamp plus embedded fields
        # that actually carry a value in this file.
        # Grey out destinations this format cannot store (e.g.
        # MediaCreateDate in PNG/JPEG) so unsupported targets are
        # visible up front instead of failing verification later.
        writable = writable_timestamp_tags(file_info.extension)
        for tag, check in self.dest_checks.items():
            if tag in writable:
                check.configure(state="normal")
            else:
                self.dest_vars[tag].set(False)
                check.configure(state="disabled")

        options = [FILE_MODIFY_SOURCE]
        options += [tag for tag in TIMESTAMP_FIELDS if self.timestamps.get(tag)]
        self.source_menu.configure(values=options)
        self.source_var.set(FILE_MODIFY_SOURCE)

        for var in self.dest_vars.values():
            var.set(False)

        self._set_result("", PALETTE["text_muted"])
        self._refresh_preview()

    # --- behavior ---------------------------------------------------------------

    def _selected_destinations(self) -> list[str]:
        return [tag for tag, var in self.dest_vars.items() if var.get()]

    def _on_selection_changed(self, _value=None):
        self._refresh_preview()

    def _refresh_preview(self):
        for child in self.preview_frame.winfo_children():
            child.destroy()

        if self.file_info is None:
            self._show_preview_hint(
                "Select a file in File Explorer to configure its metadata."
            )
            return

        destinations = self._selected_destinations()
        if not destinations:
            self._show_preview_hint("Select destination tags to preview changes.")
            return

        plan = build_plan(
            self.file_info, self.timestamps, self.source_var.get(), destinations
        )

        header = ctk.CTkFrame(self.preview_frame, fg_color="transparent")
        header.pack(fill="x", pady=(0, 4))
        ctk.CTkLabel(
            header, text="DESTINATION", text_color=PALETTE["text_muted"],
            font=("Segoe UI", 10, "bold"),
        ).pack(side="left", padx=(4, 0))
        ctk.CTkLabel(
            header, text="CURRENT VALUE   ->   NEW VALUE",
            text_color=PALETTE["text_muted"], font=("Segoe UI", 10, "bold"),
        ).pack(side="right")

        for change in plan.changes:
            row = ctk.CTkFrame(self.preview_frame, fg_color=PALETTE["border"], corner_radius=6)
            row.pack(fill="x", pady=2)

            ctk.CTkLabel(
                row, text=change.tag, text_color=PALETTE["text"],
                font=("Segoe UI", 12),
            ).pack(side="left", padx=10, pady=6)

            if change.changes_value:
                detail = f"{change.old_value or '\u2014'}   ->   {change.new_value or '\u2014'}"
                color = PALETTE["text"]
            else:
                detail = f"{change.old_value or '\u2014'}   (no change)"
                color = PALETTE["text_muted"]

            ctk.CTkLabel(
                row, text=detail, text_color=color, font=("Consolas", 11),
            ).pack(side="right", padx=10, pady=6)

        command = "exiftool " + " ".join(
            build_exiftool_args(self.source_var.get(), destinations, self.file_info.path)
        )
        ctk.CTkLabel(
            self.preview_frame, text=command, anchor="w",
            text_color=PALETTE["text_muted"], font=("Consolas", 10),
        ).pack(fill="x", pady=(8, 0))

    def _show_preview_hint(self, text):
        ctk.CTkLabel(
            self.preview_frame, text=text, text_color=PALETTE["text_muted"],
        ).pack(pady=24)

    def _validate(self):
        if self.file_info is None:
            self._set_result("Select a file first.", PALETTE["yellow"])
            return

        plan = build_plan(
            self.file_info, self.timestamps, self.source_var.get(),
            self._selected_destinations(),
        )

        if plan.issues:
            self._set_result(
                "Issues:\n" + "\n".join(f"- {issue}" for issue in plan.issues),
                PALETTE["yellow"],
            )
        elif plan.has_changes:
            count = sum(1 for change in plan.changes if change.changes_value)
            self._set_result(
                f"Valid — {count} change(s) ready for dry run.", PALETTE["green"]
            )
        else:
            self._set_result("Valid, but no values would change.", PALETTE["text_muted"])

    def _dry_run(self):
        if self.file_info is None:
            self._set_result("Select a file first.", PALETTE["yellow"])
            return

        destinations = self._selected_destinations()
        if not destinations:
            self._set_result("Select at least one destination tag.", PALETTE["yellow"])
            return

        # Fresh read from disk; nothing is written by a dry run.
        plan = execute_dry_run(
            self.engine, self.file_info, self.source_var.get(), destinations
        )

        lines = [f"Dry run for {self.file_info.name} — nothing was written."]
        lines += [f"- {issue}" for issue in plan.issues]

        changed = [change for change in plan.changes if change.changes_value]
        lines.append(
            f"{len(changed)} of {len(plan.changes)} destination(s) would change:"
        )
        for change in changed:
            lines.append(f"  {change.tag}: {change.old_value or '\u2014'}  ->  {change.new_value}")

        command = "exiftool " + " ".join(
            build_exiftool_args(self.source_var.get(), destinations, self.file_info.path)
        )
        lines.append(f"Command: {command}")

        if plan.issues or not changed:
            self._set_result("\n".join(lines), PALETTE["yellow"])
        else:
            self._set_result("\n".join(lines), PALETTE["green"])

    def _set_result(self, text, color):
        self.result_label.configure(text=text, text_color=color)