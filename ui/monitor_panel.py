"""Processing Monitor page (Milestone 6).

Job controls (source/destination selection), a live progress display, and
an activity log. The batch runs on a worker thread via core.processor.
BatchProcessor; this page only renders events drained from a queue, so the
UI thread never touches the metadata engine.

Progress is file-level only: a processed-file count is honest, byte-level
progress is not claimed (ExifTool does not reliably report rewritten bytes).

Restyle: Material 3 Expressive tonal cards, amber overline section headers,
pill action buttons and switches matching the Kotlin v2 screens. The batch
worker is wrapped so a failing processor reports to Sentry and still emits
a terminal event; the UI can never be left stuck in "Processing...".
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
from ui.theme import (
    RADIUS_LG,
    RADIUS_MD,
    button,
    card,
    checkbox,
    font,
    label,
    mono,
    option_menu,
    overline,
    switch,
)
from utils import logger, telemetry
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
        # Backup preference lives in settings; this switch is a second, live
        # view of it (the Settings page shows the same value).
        try:
            backup_default = bool(load_settings().get("backup_before_write", True))
        except Exception as exc:
            telemetry.capture_exception(exc)
            logger.error("Could not load backup preference: %s", exc)
            backup_default = True
        self.backup_var = ctk.BooleanVar(value=backup_default)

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
        config_card = card(self, corner_radius=RADIUS_LG)
        config_card.pack(fill="x", pady=(0, 14))

        header = ctk.CTkFrame(config_card, fg_color="transparent")
        header.pack(fill="x", padx=16, pady=(14, 4))
        overline(header, "Job setup").pack(side="left")

        source_row = ctk.CTkFrame(config_card, fg_color="transparent")
        source_row.pack(fill="x", padx=16, pady=(6, 8))

        label(source_row, "Copy from", size=11,
              color=PALETTE["text_muted"], anchor="w").pack(side="left")

        self.source_menu = option_menu(
            source_row,
            variable=self.source_var,
            values=[FILE_MODIFY_SOURCE, FILE_CREATE_SOURCE, *TIMESTAMP_FIELDS],
            width=300,
        )
        self.source_menu.pack(side="left", padx=12)

        dest_row = ctk.CTkFrame(config_card, fg_color="transparent")
        dest_row.pack(fill="x", padx=16, pady=(0, 10))

        label(dest_row, "Copy into", size=11,
              color=PALETTE["text_muted"], anchor="w").pack(side="left")

        dest_checks = []
        for tag in TIMESTAMP_FIELDS:
            check = checkbox(dest_row, text=tag, variable=self.dest_vars[tag])
            check.pack(side="left", padx=(10, 0))
            dest_checks.append(check)

        actions = ctk.CTkFrame(config_card, fg_color="transparent")
        actions.pack(fill="x", padx=16, pady=(0, 14))

        self.start_button = button(
            actions, text="Start batch", kind="primary", width=132,
            height=38, command=self._start,
        )
        self.start_button.pack(side="left")

        self.pause_button = button(
            actions, text="Pause", kind="tonal", width=96, height=38,
            state="disabled", command=self._toggle_pause,
        )
        self.pause_button.pack(side="left", padx=(8, 0))

        self.cancel_button = button(
            actions, text="Cancel", kind="danger", width=96, height=38,
            state="disabled", command=self._cancel,
        )
        self.cancel_button.pack(side="left", padx=(8, 12))

        # Backup toggle: same setting as the Settings page, surfaced here so
        # the choice is visible where the batch is configured.
        self.backup_check = switch(
            actions, text="Create .bak backup", variable=self.backup_var,
            command=self._on_backup_toggle, width=190,
        )
        self.backup_check.pack(side="left", padx=(6, 0))

        # Undo path for the backup above: copies every X.bak sibling back
        # over X in the loaded folder(s), asking before each step.
        self.restore_button = button(
            actions, text="Restore backups", kind="outlined", width=150,
            height=38, command=self._restore_backups,
        )
        self.restore_button.pack(side="right")

        # Config controls disabled while a job runs; stored for easy toggling.
        self._config_widgets = [self.source_menu, self.backup_check,
                                self.restore_button] + dest_checks

    def _on_backup_toggle(self):
        try:
            value = bool(self.backup_var.get())
            save_settings({"backup_before_write": value})
            if self.on_backup_change is not None:
                self.on_backup_change(value)
        except Exception as exc:
            telemetry.capture_exception(exc)
            logger.error("Could not save backup preference: %s", exc)

    def sync_backup(self, value: bool):
        """Apply a backup change made on another page (no recursion)."""
        try:
            self.backup_var.set(bool(value))
        except Exception:
            pass

    # --- restore-backup (user-requested) -----------------------------------------

    def _restore_backups(self):
        """Copy every X.bak sibling back over X in the loaded folder(s).

        Runs on the UI thread: restore copies whole files with copy2, but
        the backups MD Studio creates sit beside the media files the user
        selected, which is a bounded set. Both the restore and the optional
        .bak cleanup are confirmed with dialogs.
        """
        try:
            files = list(self.files_provider() or [])
            if not files:
                self._log("Restore needs a loaded folder \u2014 open one in File "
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
                detail += (f"\n{missing} original(s) are missing and will be "
                           f"recreated.")
            if not messagebox.askyesno("Restore backups", detail):
                self._log("Restore cancelled.")
                return

            result = restore_backups(pairs)
            for error in result["errors"]:
                self._log(f"\u2717 {error}", color=PALETTE["red"])
            summary = (f"Restored {result['restored']} file(s), recreated "
                       f"{result['recreated']} missing, failed "
                       f"{result['failed']}.")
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
        except Exception as exc:
            telemetry.capture_exception(exc)
            logger.error("Restore backups failed: %s", exc)
            self._log("Restore failed; see the log for details.",
                      color=PALETTE["red"])

    def _build_progress_card(self):
        progress_card = card(self, corner_radius=RADIUS_LG)
        progress_card.pack(fill="x", pady=(0, 14))

        header = ctk.CTkFrame(progress_card, fg_color="transparent")
        header.pack(fill="x", padx=16, pady=(14, 4))
        overline(header, "Progress").pack(side="left")
        self.elapsed_label = ctk.CTkLabel(
            header, text="", text_color=PALETTE["text_muted"],
            font=mono(10),
        )
        self.elapsed_label.pack(side="right")

        self.progress_status = ctk.CTkLabel(
            progress_card, text="Idle", anchor="w",
            text_color=PALETTE["text_muted"], font=font(12, "bold"),
        )
        self.progress_status.pack(fill="x", padx=16, pady=(4, 10))

        self.progress_bar = ctk.CTkProgressBar(
            progress_card, progress_color=PALETTE["primary"],
            fg_color=PALETTE["surface_highest"], height=12,
            corner_radius=6,
        )
        self.progress_bar.set(0)
        self.progress_bar.pack(fill="x", padx=16)

        stats = ctk.CTkFrame(progress_card, fg_color="transparent")
        stats.pack(fill="x", padx=16, pady=(10, 14))

        self.counts_label = ctk.CTkLabel(
            stats, text="Completed 0   |   Failed 0   |   Skipped 0",
            text_color=PALETTE["text_muted"], font=font(11),
        )
        self.counts_label.pack(side="left")

    def _build_log_card(self):
        log_card = card(self, corner_radius=RADIUS_LG)
        log_card.pack(fill="both", expand=True)

        header = ctk.CTkFrame(log_card, fg_color="transparent")
        header.pack(fill="x", padx=16, pady=(14, 8))
        overline(header, "Activity").pack(side="left")

        self.log_box = ctk.CTkTextbox(
            log_card, fg_color=PALETTE["surface_lowest"],
            text_color=PALETTE["text_muted"], font=mono(10),
            border_width=1, border_color=PALETTE["outline_variant"],
            corner_radius=RADIUS_MD, activate_scrollbars=True,
        )
        self.log_box.pack(fill="both", expand=True, padx=16, pady=(0, 14))
        try:
            self.log_box.configure(state="disabled")
        except Exception:
            pass

    # --- job controls --------------------------------------------------------------

    def _selected_destinations(self) -> list[str]:
        return [tag for tag, var in self.dest_vars.items() if var.get()]

    def _start(self):
        if self.running:
            return
        try:
            files = list(self.files_provider() or [])
            if not files:
                self._log("No files to process \u2014 load a folder in File "
                          "Explorer first.")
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
        except Exception as exc:
            telemetry.capture_exception(exc)
            logger.error("Could not start batch: %s", exc)
            self._log(f"Could not start batch: {exc}", color=PALETTE["red"])
            self.running = False
            return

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

        processor = self.processor
        events = self.events
        try:
            threading.Thread(
                target=self._run_processor, args=(processor, events),
                daemon=True,
            ).start()
        except Exception as exc:
            telemetry.capture_exception(exc)
            logger.error("Could not launch batch worker: %s", exc)
            self._finish(self._failure_summary(errors=str(exc)))
            return
        self._poll_events()

    def _run_processor(self, processor, events):
        """Worker thread wrapper: never let an exception strand the UI.

        A batch processor failure is reported to Sentry and followed by a
        synthetic "finished" event so the controls reset and the failure is
        visible in the activity log and History.
        """
        try:
            processor.run()
        except Exception as exc:
            telemetry.capture_exception(exc)
            logger.error("Batch worker failed: %s", exc)
            summary = self._failure_summary(errors=str(exc))
            try:
                events.put({"kind": "finished", "summary": summary})
            except Exception:
                pass

    def _failure_summary(self, errors: str = "") -> dict:
        elapsed = 0.0
        if self.job_started is not None:
            elapsed = round(time.perf_counter() - self.job_started, 1)
        return {
            "total": self.job_total,
            "processed": 0,
            "counts": {COMPLETED: 0, FAILED: 1, SKIPPED: 0},
            "cancelled": False,
            "elapsed": elapsed,
            "source_tag": self.source_var.get(),
            "destinations": self._selected_destinations(),
            "files": [],
            "error": errors or "The batch stopped unexpectedly.",
        }

    def _toggle_pause(self):
        if not self.running or self.processor is None:
            return
        try:
            if self.pause_button.cget("text") == "Pause":
                self.processor.pause()
                self.pause_button.configure(text="Resume")
                self.progress_status.configure(
                    text="Paused (finishing current file).",
                    text_color=PALETTE["yellow"],
                )
                self._log("Pause requested \u2014 job stops after the current file.")
            else:
                self.processor.resume()
                self.pause_button.configure(text="Pause")
                self.progress_status.configure(
                    text="Resumed.",
                    text_color=PALETTE["primary"],
                )
                self._log("Resumed.")
        except Exception as exc:
            telemetry.capture_exception(exc)
            logger.error("Pause toggle failed: %s", exc)

    def _cancel(self):
        if not self.running or self.processor is None:
            return
        self.processor.cancel()
        self.cancel_button.configure(state="disabled")
        self._log("Cancel requested \u2014 job stops before the next file.")

    def _set_controls(self, running: bool):
        state = "disabled" if running else "normal"
        for widget in self._config_widgets:
            try:
                widget.configure(state=state)
            except Exception:
                pass
        for widget, widget_state, text in (
            (self.start_button, state, None),
            (self.pause_button, "normal" if running else "disabled", "Pause"),
            (self.cancel_button, "normal" if running else "disabled", None),
        ):
            try:
                if text is not None:
                    widget.configure(state=widget_state, text=text)
                else:
                    widget.configure(state=widget_state)
            except Exception:
                pass

    # --- event polling ------------------------------------------------------------

    def _poll_events(self):
        """Drain worker events onto the widgets (UI thread only)."""
        if not self.running or self.events is None:
            return

        try:
            while True:
                event = self.events.get_nowait()
                try:
                    self._handle_event(event)
                except Exception as exc:
                    telemetry.capture_exception(exc)
                    logger.error("Monitor event error: %s", exc)
        except queue.Empty:
            pass
        except Exception as exc:
            telemetry.capture_exception(exc)
            logger.error("Monitor poll error: %s", exc)

        try:
            self._refresh_elapsed()
        except Exception:
            pass

        if self.running:
            try:
                self.after(_POLL_MS, self._poll_events)
            except Exception:
                pass

    def _handle_event(self, event):
        if not isinstance(event, dict):
            return
        kind = event.get("kind")

        if kind == "start":
            self.job_total = event.get("total", self.job_total)
            self.progress_status.configure(
                text=f"Processing 0/{self.job_total} files...",
                text_color=PALETTE["primary"],
            )

        elif kind == "current":
            self.progress_status.configure(
                text=f"Processing {event.get('index', 0) + 1}/"
                     f"{self.job_total} \u2014 {event.get('name', '')}",
                text_color=PALETTE["primary"],
            )

        elif kind == "file":
            result = event.get("result")
            if result is None:
                return
            status = getattr(result, "status", SKIPPED)
            self._counters[status] = self._counters.get(status, 0) + 1
            self._set_counts(
                self._counters[COMPLETED],
                self._counters[FAILED],
                self._counters[SKIPPED],
            )
            icon = {COMPLETED: "\u2713", FAILED: "\u2717",
                    SKIPPED: "\u2296"}.get(status, "\u2022")
            color = {
                COMPLETED: PALETTE["green"],
                FAILED: PALETTE["red"],
                SKIPPED: PALETTE["yellow"],
            }.get(status, PALETTE["text_muted"])
            self._log(f"{icon} {getattr(result, 'name', '?')}: "
                      f"{getattr(result, 'message', '')}", color=color)
            done = sum(self._counters.values())
            self.progress_bar.set(min(1.0, done / max(1, self.job_total)))

        elif kind == "finished":
            self._finish(event.get("summary") or {})

    def _finish(self, summary):
        self.running = False
        self.processor = None
        self._set_controls(running=False)
        try:
            self.progress_bar.set(1.0)
        except Exception:
            pass

        if self.on_job_finished is not None:
            try:
                self.on_job_finished(dict(summary))
            except Exception as exc:
                # History must never break the monitor display.
                telemetry.capture_exception(exc)
                logger.error("Could not record job history: %s", exc)
                self._log("Could not record this job in History.")

        counts = summary.get("counts") or {}
        elapsed = summary.get("elapsed", 0)
        error = summary.get("error")
        if summary.get("cancelled"):
            text = (
                f"Cancelled after {summary.get('processed', 0)}/"
                f"{summary.get('total', 0)} files \u2014 "
                f"{counts.get(COMPLETED, 0)} done, "
                f"{counts.get(FAILED, 0)} failed, "
                f"{counts.get(SKIPPED, 0)} skipped in {_fmt_time(elapsed)}."
            )
            self.progress_status.configure(text=text,
                                            text_color=PALETTE["yellow"])
            self._log("Batch cancelled by user.", color=PALETTE["yellow"])
            if self.on_status:
                self.on_status("Cancelled", PALETTE["yellow"])
        elif error:
            text = f"Batch failed \u2014 {error}"
            self.progress_status.configure(text=text, text_color=PALETTE["red"])
            self._log(text, color=PALETTE["red"])
            if self.on_status:
                self.on_status("Batch failed", PALETTE["red"])
        else:
            text = (
                f"Done \u2014 {counts.get(COMPLETED, 0)} completed, "
                f"{counts.get(FAILED, 0)} failed, "
                f"{counts.get(SKIPPED, 0)} skipped in {_fmt_time(elapsed)}."
            )
            self.progress_status.configure(
                text=text,
                text_color=PALETTE["green"]
                if counts.get(FAILED, 0) == 0 else PALETTE["yellow"],
            )
            self._log("Batch finished.", color=PALETTE["green"])
            if self.on_status:
                self.on_status(
                    f"Batch finished: {counts.get(COMPLETED, 0)} completed, "
                    f"{counts.get(FAILED, 0)} failed, "
                    f"{counts.get(SKIPPED, 0)} skipped"
                )

    # --- helpers ---------------------------------------------------------------------

    def _refresh_elapsed(self):
        if self.job_started is not None:
            self.elapsed_label.configure(
                text=_fmt_time(time.perf_counter() - self.job_started))

    def _set_counts(self, completed, failed, skipped):
        self.counts_label.configure(
            text=f"Completed {completed}   |   Failed {failed}   |   Skipped {skipped}"
        )

    def _log(self, line, color=None):
        try:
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
        except Exception:
            # Logging must never raise into the UI (window may be closing).
            pass


def _fmt_time(seconds: float) -> str:
    try:
        seconds = max(0, int(seconds))
    except (TypeError, ValueError):
        seconds = 0
    minutes, secs = divmod(seconds, 60)
    return f"{minutes}m {secs:02d}s" if minutes else f"{secs}s"
