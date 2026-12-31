"""History page (Milestone 7).

Lists finished batch jobs from the persistent store (utils.logger) and can
export a plain-text report. Read-only review - jobs are never re-run from
here. All data comes from logs/history.json via the logger module, so the
page holds no state of its own beyond the widget tree.

Restyle: Material 3 Expressive tonal job cards, tinted status pills, pill
actions in a tonal toolbar and an icon-disc empty state, mirroring the
Kotlin v2 History screen.
"""

from tkinter import filedialog, messagebox

import customtkinter as ctk

from config import PALETTE
from ui.theme import (
    RADIUS_LG,
    RADIUS_MD,
    button,
    card,
    chip,
    font,
    icon_disc,
    label,
    mono,
    overline,
)
from utils import logger, telemetry


class HistoryPanel(ctk.CTkFrame):
    """Review previous processing jobs and export a report."""

    def __init__(self, master):
        super().__init__(master, fg_color="transparent")
        self._build()
        self.refresh()

    def _build(self):
        toolbar = card(self, corner_radius=RADIUS_LG)
        toolbar.pack(fill="x", pady=(0, 14))

        heading = ctk.CTkFrame(toolbar, fg_color="transparent")
        heading.pack(side="left", padx=(18, 8), pady=14)
        overline(heading, "Recorded jobs").pack(anchor="w")
        self.count_label = ctk.CTkLabel(
            heading, text="", text_color=PALETTE["text_muted"],
            font=font(11),
        )
        self.count_label.pack(anchor="w", pady=(2, 0))

        button(
            toolbar, text="Clear", kind="danger", width=84, height=38,
            command=self._clear,
        ).pack(side="right", padx=(8, 16), pady=12)

        button(
            toolbar, text="Export report...", kind="tonal", width=142,
            height=38, command=self._export,
        ).pack(side="right", padx=(8, 0), pady=12)

        button(
            toolbar, text="Refresh", kind="outlined", width=96, height=38,
            command=self.refresh,
        ).pack(side="right", padx=(8, 0), pady=12)

        self.list_frame = ctk.CTkScrollableFrame(
            self, fg_color="transparent",
            scrollbar_button_color=PALETTE["outline"],
            scrollbar_button_hover_color=PALETTE["primary"],
        )
        self.list_frame.pack(fill="both", expand=True)

    # --- behavior -----------------------------------------------------------

    def refresh(self):
        """Reload the job list from storage."""
        try:
            for child in self.list_frame.winfo_children():
                child.destroy()
        except Exception:
            pass

        try:
            raw_jobs = logger.get_processing_history()
            jobs = [job for job in raw_jobs if isinstance(job, dict)]
        except Exception as exc:
            telemetry.capture_exception(exc)
            logger.error("Could not load processing history: %s", exc)
            jobs = []

        try:
            self.count_label.configure(text=f"({len(jobs)})")
        except Exception:
            pass

        if not jobs:
            empty = ctk.CTkFrame(self.list_frame, fg_color="transparent")
            empty.pack(fill="both", expand=True, pady=40)
            icon_disc(
                empty, "history", PALETTE["primary"], size=64,
                bg_key="primary_container", icon_size=30,
                fallback="\u25f7",
            ).pack(pady=(0, 12))
            label(
                empty,
                "No processing jobs recorded yet. Run a batch on the "
                "Monitor page to build history.",
                size=11, color=PALETTE["text_muted"], justify="center",
            ).pack()
            return

        for job in jobs:
            try:
                self._add_row(job)
            except Exception as exc:
                telemetry.capture_exception(exc)
                logger.error("Could not render history row: %s", exc)

    @staticmethod
    def _as_list(value) -> list:
        if isinstance(value, (list, tuple)):
            return list(value)
        return []

    def _add_row(self, job):
        counts = job.get("counts") or {}
        if not isinstance(counts, dict):
            counts = {}
        cancelled = bool(job.get("cancelled"))
        state = "Cancelled" if cancelled else "Finished"
        state_color = PALETTE["yellow"] if cancelled else PALETTE["green"]
        destinations = self._as_list(job.get("destinations"))
        files = self._as_list(job.get("files"))

        row = card(self.list_frame, corner_radius=RADIUS_MD)
        row.pack(fill="x", padx=2, pady=5)

        top = ctk.CTkFrame(row, fg_color="transparent")
        top.pack(fill="x", padx=14, pady=(12, 2))

        ctk.CTkLabel(
            top, text="\u25cf", text_color=state_color,
            font=font(9), width=14,
        ).pack(side="left", padx=(0, 4))

        label(
            top, f"{job.get('finished', '?')}  \u00b7  {state}",
            size=12, weight="bold", color=PALETTE["text"], anchor="w",
        ).pack(side="left")

        chip(top, state, state_color,
             background=PALETTE["surface_low"]).pack(side="right")

        route = (f"{job.get('source_tag')} \u2192 "
                 f"{', '.join(map(str, destinations))}")
        label(row, route, size=11, color=PALETTE["text_muted"],
              anchor="w").pack(fill="x", padx=14, pady=(0, 2))

        totals = (
            f"{counts.get('completed', 0)} completed, "
            f"{counts.get('failed', 0)} failed, "
            f"{counts.get('skipped', 0)} skipped   |   "
            f"{job.get('elapsed', 0)}s"
        )
        label(row, totals, size=10, color=PALETTE["text_muted"],
              anchor="w").pack(fill="x", padx=14)

        if files:
            shown = ", ".join(map(str, files[:5]))
            if len(files) > 5:
                shown += f"  (+{len(files) - 5} more)"
            ctk.CTkLabel(
                row, text=shown, text_color=PALETTE["text_muted"],
                font=mono(10), anchor="w", justify="left",
            ).pack(fill="x", padx=14, pady=(4, 12))
        else:
            ctk.CTkFrame(row, height=8, fg_color="transparent").pack()

    def _export(self):
        try:
            jobs = logger.get_processing_history()
        except Exception as exc:
            telemetry.capture_exception(exc)
            logger.error("Could not read history for export: %s", exc)
            jobs = []
        if not jobs:
            messagebox.showinfo("History", "Nothing to export yet.")
            return

        path = filedialog.asksaveasfilename(
            title="Export history report",
            defaultextension=".txt",
            initialfile="metastudio_history.txt",
            filetypes=[("Text report", "*.txt")],
        )
        if not path:
            return

        try:
            target = logger.export_report(path, jobs)
            messagebox.showinfo("History", f"Report saved to:\n{target}")
        except Exception as exc:
            telemetry.capture_exception(exc)
            logger.error("History export failed: %s", exc)
            messagebox.showerror(
                "History", f"Could not write the report:\n{exc}")

    def _clear(self):
        try:
            if not logger.get_processing_history():
                return
            if messagebox.askyesno("History", "Clear all recorded jobs?"):
                logger.clear_history()
                self.refresh()
        except Exception as exc:
            telemetry.capture_exception(exc)
            logger.error("Could not clear history: %s", exc)
