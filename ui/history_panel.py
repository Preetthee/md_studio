"""History page (Milestone 7).

Lists finished batch jobs from the persistent store (utils.logger) and can
export a plain-text report. Read-only review — jobs are never re-run from
here. All data comes from logs/history.json via the logger module, so the
page holds no state of its own beyond the widget tree.
"""

from tkinter import filedialog, messagebox

import customtkinter as ctk

from config import PALETTE
from utils import logger


class HistoryPanel(ctk.CTkFrame):
    """Review previous processing jobs and export a report."""

    def __init__(self, master):
        super().__init__(master, fg_color="transparent")
        self._build()
        self.refresh()

    def _build(self):
        card = ctk.CTkFrame(self, fg_color=PALETTE["card"], corner_radius=10)
        card.pack(fill="x", pady=(0, 12))

        ctk.CTkLabel(
            card, text="Previous processing jobs",
            text_color=PALETTE["text"], font=("Segoe UI", 12),
        ).pack(side="left", padx=14, pady=10)

        self.count_label = ctk.CTkLabel(
            card, text="", text_color=PALETTE["text_muted"],
            font=("Segoe UI", 11),
        )
        self.count_label.pack(side="left", padx=8)

        ctk.CTkButton(
            card, text="Refresh", width=90, height=30, command=self.refresh,
            fg_color=PALETTE["border"], hover_color=PALETTE["accent"],
            text_color=PALETTE["text"],
        ).pack(side="right", padx=(0, 8), pady=8)

        ctk.CTkButton(
            card, text="Export report...", width=120, height=30,
            command=self._export,
            fg_color=PALETTE["border"], hover_color=PALETTE["accent"],
            text_color=PALETTE["text"],
        ).pack(side="right", padx=(0, 8), pady=8)

        ctk.CTkButton(
            card, text="Clear", width=80, height=30, command=self._clear,
            fg_color=PALETTE["border"], hover_color=PALETTE["red"],
            text_color=PALETTE["text"],
        ).pack(side="right", pady=8)

        self.list_frame = ctk.CTkScrollableFrame(
            self, fg_color=PALETTE["card"], corner_radius=10,
            label_text="",
        )
        self.list_frame.pack(fill="both", expand=True)

    # --- behavior -----------------------------------------------------------

    def refresh(self):
        """Reload the job list from storage."""
        for child in self.list_frame.winfo_children():
            child.destroy()

        jobs = logger.get_processing_history()
        self.count_label.configure(text=f"({len(jobs)})")

        if not jobs:
            ctk.CTkLabel(
                self.list_frame,
                text="No processing jobs recorded yet. Run a batch on the "
                "Monitor page to build history.",
                text_color=PALETTE["text_muted"],
            ).pack(pady=24)
            return

        for job in jobs:
            self._add_row(job)

    def _add_row(self, job):
        counts = job.get("counts", {})
        state = "Cancelled" if job.get("cancelled") else "Finished"
        title = (
            f"{job.get('finished', '?')}  —  {state}"
        )
        detail = (
            f"{job.get('source_tag')} -> {', '.join(job.get('destinations', []))}   |   "
            f"{counts.get('completed', 0)} completed, {counts.get('failed', 0)} failed, "
            f"{counts.get('skipped', 0)} skipped   |   {job.get('elapsed', 0)}s"
        )

        row = ctk.CTkFrame(self.list_frame, fg_color=PALETTE["border"],
                           corner_radius=8)
        row.pack(fill="x", padx=10, pady=4)

        ctk.CTkLabel(
            row, text=title, text_color=PALETTE["text"],
            font=("Segoe UI", 12, "bold"), anchor="w",
        ).pack(fill="x", padx=12, pady=(8, 0))

        ctk.CTkLabel(
            row, text=detail, text_color=PALETTE["text_muted"],
            font=("Consolas", 10), anchor="w", justify="left",
        ).pack(fill="x", padx=12, pady=(0, 8))

        files = job.get("files", [])
        if files:
            shown = ", ".join(files[:5])
            if len(files) > 5:
                shown += f"  (+{len(files) - 5} more)"
            ctk.CTkLabel(
                row, text=shown, text_color=PALETTE["text_muted"],
                font=("Consolas", 10), anchor="w",
            ).pack(fill="x", padx=12, pady=(0, 8))

    def _export(self):
        jobs = logger.get_processing_history()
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
        except OSError as error:
            messagebox.showerror("History", f"Could not write the report:\n{error}")

    def _clear(self):
        if not logger.get_processing_history():
            return
        if messagebox.askyesno("History", "Clear all recorded jobs?"):
            logger.clear_history()
            self.refresh()