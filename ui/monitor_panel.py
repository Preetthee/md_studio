"""Processing Monitor page (Milestone 6).

Job controls (source/destination selection), a live progress display, and
an activity log. The batch runs on a worker thread via core.processor.
BatchProcessor; this page only renders events drained from a queue, so the
UI thread never touches the metadata engine.

Progress is file-level only: a processed-file count is honest, byte-level
progress is not claimed (ExifTool does not reliably report rewritten bytes).
"""

import queue
import threading
import time
from tkinter import messagebox

import customtkinter as ctk

from config import PALETTE
from core.metadata import TIMESTAMP_FIELDS
from core.processor import (
    COMPLETED,
    FAILED,
    FILE_CREATE_SOURCE,
    FILE_MODIFY_SOURCE,
    SKIPPED,
    BatchJob,
    BatchProcessor,
    find_backups,
    restore_backups,
)
from utils.settings import load_settings, save_settings

_POLL_MS = 120

# The activity log is a Tk text widget; every batch line lives in RAM.
# Past the cap, the oldest lines are dropped so a 50,000-file batch cannot
# grow the widget (and memory) without bound. The counter counts inserted
# lines; trimming keeps the most recent _LOG_KEEP_LINES of them.
_LOG_MAX_LINES = 4000
_LOG_KEEP_LINES = 2000


class MonitorPanel(ctk.CTkFrame):
    """Configure and observe a metadata batch over the Explorer's file list."""

    def __init__(self, master, engine, files_provider, on_status=None,
                 on_job_finished=None, on_backup_change=None):
        super().__init__(master, fg_color="transparent")
        self.engine = engine
        # Callable returning list[FileInfo] for the currently loaded folder.
        self.files_provider = files_provider
        self.on_status = on_status
        # Called with the finished-job summary dict (history recording).
        self.on_job_finished = on_job_finished
        # Called with the new backup value so the Settings page stays in sync.
        self.on_backup_change = on_backup_change

        self.source_var = ctk.StringVar(value=FILE_MODIFY_SOURCE)
        # Default matches the project's original workflow: every embedded
        # date field copied from the filesystem timestamp.
        self.dest_vars = {tag: ctk.BooleanVar(value=True) for tag in TIMESTAMP_FIELDS}
        # Backup preference lives in settings; this checkbox is a second,
        # live view of it (the Settings page shows the same value).
        self.backup_var = ctk.BooleanVar(
            value=bool(load_settings().get("backup_before_write", True))
        )

        self.processor: "BatchProcessor | None" = None
        self.events: "queue.Queue | None" = None
        self.running = False
        self.job_started = None
        self.job_total = 0
        self._counters = {COMPLETED: 0, FAILED: 0, SKIPPED: 0}
        self._log_tags_done: set[str] = set()
        self._log_line_count = 0

        self._build()

    # --- construction -----------------------------------------------------------

    def _build(self):
        self._build_config_card()
        self._build_progress_card()
        self._build_log_card()

    def _build_config_card(self):
        card = ctk.CTkFrame(self, fg_color=PALETTE["card"], corner_radius=10)
        card.pack(fill="x", pady=(0, 12))

        source_row = ctk.CTkFrame(card, fg_color="transparent")
        source_row.pack(fill="x", padx=14, pady=(12, 4))

        ctk.CTkLabel(
            source_row, text="Copy from", text_color=PALETTE["text"],
            font=("Segoe UI", 12),
        ).pack(side="left")

        self.source_menu = ctk.CTkOptionMenu(
            source_row,
            variable=self.source_var,
            values=[FILE_MODIFY_SOURCE, FILE_CREATE_SOURCE, *TIMESTAMP_FIELDS],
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
        dest_row.pack(fill="x", padx=14, pady=(4, 8))

        ctk.CTkLabel(
            dest_row, text="Copy into", text_color=PALETTE["text"],
            font=("Segoe UI", 12),
        ).pack(side="left")

        for tag in TIMESTAMP_FIELDS:
            ctk.CTkCheckBox(
                dest_row, text=tag, variable=self.dest_vars[tag],
                fg_color=PALETTE["accent"], text_color=PALETTE["text_muted"],
            ).pack(side="left", padx=10)

        actions = ctk.CTkFrame(card, fg_color="transparent")
        actions.pack(fill="x", padx=14, pady=(0, 12))

        self.start_button = ctk.CTkButton(
            actions, text="Start batch", width=110, height=32,
            command=self._start,
            fg_color=PALETTE["accent"], hover_color=PALETTE["accent_hover"],
            text_color=PALETTE["on_accent"],
        )
        self.start_button.pack(side="left")

        self.pause_button = ctk.CTkButton(
            actions, text="Pause", width=90, height=32, state="disabled",
            command=self._toggle_pause,
            fg_color=PALETTE["border"], hover_color=PALETTE["accent"],
            text_color=PALETTE["text"],
        )
        self.pause_button.pack(side="left", padx=8)

        self.cancel_button = ctk.CTkButton(
            actions, text="Cancel", width=90, height=32, state="disabled",
            command=self._cancel,
            fg_color=PALETTE["border"], hover_color=PALETTE["red"],
            text_color=PALETTE["text"],
        )
        self.cancel_button.pack(side="left")

        # Backup toggle: same setting as the Settings page, surfaced here so
        # the choice is visible where the batch is configured.
        self.backup_check = ctk.CTkCheckBox(
            actions, text="Create .bak backup", variable=self.backup_var,
            command=self._on_backup_toggle,
            fg_color=PALETTE["accent"], text_color=PALETTE["text_muted"],
        )
        self.backup_check.pack(side="left", padx=14)

        # Undo path for the backup above: copies every X.bak sibling back
        # over X in the loaded folder(s), asking before each step.
        self.restore_button = ctk.CTkButton(
            actions, text="Restore backups", width=120, height=32,
            command=self._restore_backups,
            fg_color=PALETTE["border"], hover_color=PALETTE["accent"],
            text_color=PALETTE["text"],
        )
        self.restore_button.pack(side="left")

        # Config controls disabled while a job runs; stored for easy toggling.
        self._config_widgets = [self.source_menu, self.backup_check,
                                self.restore_button] + [
            c for c in dest_row.winfo_children() if isinstance(c, ctk.CTkCheckBox)
        ]

    def _on_backup_toggle(self):
        value = bool(self.backup_var.get())
        save_settings({"backup_before_write": value})
        if self.on_backup_change is not None:
            self.on_backup_change(value)

    def sync_backup(self, value: bool):
        """Apply a backup change made on another page (no recursion)."""
        self.backup_var.set(bool(value))

    # --- restore-backup (user-requested) -----------------------------------------

    def _restore_backups(self):
        """Copy every X.bak sibling back over X in the loaded folder(s).

        Runs on the UI thread: restore copies whole files with copy2, but
        the backups MD Studio creates sit beside the media files the user
        selected, which is a bounded set. Both the restore and the optional
        .bak cleanup are confirmed with dialogs.
        """
        files = list(self.files_provider() or [])
        if not files:
            self._log("Restore needs a loaded folder — open one in File "
                      "Explorer first.")
            return

        directories = sorted({str(item.path.parent) for item in files})
        pairs = find_backups(directories)
        if not pairs:
            self._log("No .bak backups found for the loaded folder's media "
                      "files.")
            return

        missing = sum(1 for original, _ in pairs if not original.exists())
        detail = (f"Restore {len(pairs)} backup file(s) over their "
                  f"originals?")
        if missing:
            detail += f"\n{missing} original(s) are missing and will be recreated."
        if not messagebox.askyesno("Restore backups", detail):
            self._log("Restore cancelled.")
            return

        result = restore_backups(pairs)
        for error in result["errors"]:
            self._log(f"\u2717 {error}", color=PALETTE["red"])
        summary = (f"Restored {result['restored']} file(s), recreated "
                   f"{result['recreated']} missing, failed {result['failed']}.")
        self._log(summary,
                  color=PALETTE["green"] if result["failed"] == 0
                  else PALETTE["yellow"])

        if result["restored"] + result["recreated"] == 0:
            return

        # User's choice on cleanup: the backups stay by default so the
        # restore can be repeated; deleting is offered once, here.
        if messagebox.askyesno("Restore backups",
                               "Delete the .bak files now?"):
            deleted = 0
            for _original, backup in pairs:
                try:
                    backup.unlink()
                    deleted += 1
                except OSError:
                    pass
            self._log(f"Deleted {deleted} of {len(pairs)} .bak file(s).")

    def _build_progress_card(self):
        card = ctk.CTkFrame(self, fg_color=PALETTE["card"], corner_radius=10)
        card.pack(fill="x", pady=(0, 12))

        self.progress_status = ctk.CTkLabel(
            card, text="Idle", anchor="w", text_color=PALETTE["text_muted"],
            font=("Segoe UI", 12),
        )
        self.progress_status.pack(fill="x", padx=14, pady=(12, 6))

        self.progress_bar = ctk.CTkProgressBar(
            card, progress_color=PALETTE["accent"], fg_color=PALETTE["border"],
            height=10,
        )
        self.progress_bar.set(0)
        self.progress_bar.pack(fill="x", padx=14)

        stats = ctk.CTkFrame(card, fg_color="transparent")
        stats.pack(fill="x", padx=14, pady=(8, 12))

        self.counts_label = ctk.CTkLabel(
            stats, text="Completed 0   |   Failed 0   |   Skipped 0",
            text_color=PALETTE["text_muted"], font=("Segoe UI", 11),
        )
        self.counts_label.pack(side="left")

        self.elapsed_label = ctk.CTkLabel(
            stats, text="", text_color=PALETTE["text_muted"],
            font=("Consolas", 11),
        )
        self.elapsed_label.pack(side="right")

    def _build_log_card(self):
        card = ctk.CTkFrame(self, fg_color=PALETTE["card"], corner_radius=10)
        card.pack(fill="both", expand=True)

        ctk.CTkLabel(
            card, text="Activity", anchor="w", text_color=PALETTE["text_muted"],
            font=("Segoe UI", 10, "bold"),
        ).pack(fill="x", padx=14, pady=(10, 4))

        self.log_box = ctk.CTkTextbox(
            card, fg_color=PALETTE["bg"], text_color=PALETTE["text_muted"],
            font=("Consolas", 10), activate_scrollbars=True,
        )
        self.log_box.pack(fill="both", expand=True, padx=14, pady=(0, 12))
        self.log_box.configure(state="disabled")

    # --- job controls --------------------------------------------------------------

    def _selected_destinations(self) -> list[str]:
        return [tag for tag, var in self.dest_vars.items() if var.get()]

    def _start(self):
        if self.running:
            return

        files = list(self.files_provider() or [])
        if not files:
            self._log("No files to process — load a folder in File Explorer first.")
            return

        destinations = self._selected_destinations()
        if not destinations:
            self._log("Select at least one destination tag before starting.")
            return

        job = BatchJob(files=files, source_tag=self.source_var.get(),
                       destinations=destinations)
        self.events = queue.Queue()
        self.processor = BatchProcessor(
            engine=self.engine, job=job, events=self.events,
            backup=bool(self.backup_var.get()),
        )

        self.running = True
        self.job_started = time.perf_counter()
        self.job_total = len(files)
        self._counters = {COMPLETED: 0, FAILED: 0, SKIPPED: 0}
        self.progress_bar.set(0)
        self._set_counts(0, 0, 0)
        self._set_controls(running=True)
        self.progress_status.configure(
            text=f"Starting batch of {len(files)} file(s)...",
            text_color=PALETTE["yellow"],
        )
        self._log(
            f"Batch started: source '{job.source_tag}' -> "
            f"{', '.join(job.destinations)} on {len(files)} file(s)."
        )
        if self.on_status:
            self.on_status("Processing...", PALETTE["yellow"])

        threading.Thread(target=self.processor.run, daemon=True).start()
        self._poll_events()

    def _toggle_pause(self):
        if not self.running or self.processor is None:
            return
        if self.pause_button.cget("text") == "Pause":
            self.processor.pause()
            self.pause_button.configure(text="Resume")
            self.progress_status.configure(text="Paused (finishing current file).",
                                           text_color=PALETTE["yellow"])
            self._log("Pause requested — job stops after the current file.")
        else:
            self.processor.resume()
            self.pause_button.configure(text="Pause")
            self._log("Resumed.")

    def _cancel(self):
        if not self.running or self.processor is None:
            return
        self.processor.cancel()
        self.cancel_button.configure(state="disabled")
        self._log("Cancel requested — job stops before the next file.")

    def _set_controls(self, running: bool):
        state = "disabled" if running else "normal"
        for widget in self._config_widgets:
            widget.configure(state=state)
        self.start_button.configure(state=state)
        self.pause_button.configure(
            state="normal" if running else "disabled",
            text="Pause",
        )
        self.cancel_button.configure(state="normal" if running else "disabled")

    # --- event polling ------------------------------------------------------------

    def _poll_events(self):
        """Drain worker events onto the widgets (UI thread only)."""
        if not self.running or self.events is None:
            return

        try:
            while True:
                event = self.events.get_nowait()
                self._handle_event(event)
        except queue.Empty:
            pass

        self._refresh_elapsed()

        if self.running:
            self.after(_POLL_MS, self._poll_events)

    def _handle_event(self, event):
        kind = event.get("kind")

        if kind == "start":
            self.job_total = event["total"]
            self.progress_status.configure(
                text=f"Processing 0/{self.job_total} files...",
                text_color=PALETTE["accent"],
            )

        elif kind == "current":
            self.progress_status.configure(
                text=f"Processing {event['index'] + 1}/{self.job_total} — "
                f"{event['name']}",
                text_color=PALETTE["accent"],
            )

        elif kind == "file":
            result = event["result"]
            self._counters[result.status] += 1
            self._set_counts(
                self._counters[COMPLETED],
                self._counters[FAILED],
                self._counters[SKIPPED],
            )
            icon = {COMPLETED: "\u2713", FAILED: "\u2717", SKIPPED: "\u2296"}[result.status]
            color = {
                COMPLETED: PALETTE["green"],
                FAILED: PALETTE["red"],
                SKIPPED: PALETTE["yellow"],
            }[result.status]
            self._log(f"{icon} {result.name}: {result.message}", color=color)
            done = sum(self._counters.values())
            self.progress_bar.set(done / max(1, self.job_total))

        elif kind == "finished":
            self._finish(event["summary"])

    def _finish(self, summary):
        self.running = False
        self.processor = None
        self._set_controls(running=False)
        self.progress_bar.set(1.0)

        if self.on_job_finished is not None:
            try:
                self.on_job_finished(dict(summary))
            except Exception:
                # History must never break the monitor display.
                self._log("Could not record this job in History.")

        counts = summary["counts"]
        if summary["cancelled"]:
            text = (
                f"Cancelled after {summary['processed']}/{summary['total']} files "
                f"— {counts[COMPLETED]} done, {counts[FAILED]} failed, "
                f"{counts[SKIPPED]} skipped in {_fmt_time(summary['elapsed'])}."
            )
            self.progress_status.configure(text=text, text_color=PALETTE["yellow"])
            self._log("Batch cancelled by user.", color=PALETTE["yellow"])
            if self.on_status:
                self.on_status("Cancelled", PALETTE["yellow"])
        else:
            text = (
                f"Done — {counts[COMPLETED]} completed, {counts[FAILED]} failed, "
                f"{counts[SKIPPED]} skipped in {_fmt_time(summary['elapsed'])}."
            )
            self.progress_status.configure(
                text=text,
                text_color=PALETTE["green"] if counts[FAILED] == 0 else PALETTE["yellow"],
            )
            self._log("Batch finished.", color=PALETTE["green"])
            if self.on_status:
                self.on_status(
                    f"Batch finished: {counts[COMPLETED]} completed, "
                    f"{counts[FAILED]} failed, {counts[SKIPPED]} skipped"
                )

    # --- helpers ---------------------------------------------------------------------

    def _refresh_elapsed(self):
        if self.job_started is not None:
            self.elapsed_label.configure(text=_fmt_time(time.perf_counter() - self.job_started))

    def _set_counts(self, completed, failed, skipped):
        self.counts_label.configure(
            text=f"Completed {completed}   |   Failed {failed}   |   Skipped {skipped}"
        )

    def _log(self, line, color=None):
        self.log_box.configure(state="normal")
        start = self.log_box.index("end-1c")
        self.log_box.insert("end", line + "\n")
        if color and color not in self._log_tags_done:
            self.log_box.tag_config(color, foreground=color)
            self._log_tags_done.add(color)
        if color:
            self.log_box.tag_add(color, start, f"{start} linestart")
        self.log_box.see("end")
        self.log_box.configure(state="disabled")

        # Bound memory: trim the oldest lines once the log grows too long.
        # "end-Nlines" keeps the freshest lines; earlier color tags shift
        # with the text, so only old (scrolled-away) history loses exact
        # coloring, which nobody sees anyway.
        self._log_line_count += 1
        if self._log_line_count > _LOG_MAX_LINES:
            self.log_box.delete(
                "1.0", f"end-{_LOG_MAX_LINES - _LOG_KEEP_LINES}lines"
            )
            self._log_line_count = _LOG_KEEP_LINES


def _fmt_time(seconds: float) -> str:
    seconds = max(0, int(seconds))
    minutes, secs = divmod(seconds, 60)
    return f"{minutes}m {secs:02d}s" if minutes else f"{secs}s"