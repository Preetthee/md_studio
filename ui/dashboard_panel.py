"""Dashboard page: at-a-glance overview and quick actions (Phase C5).

Read-only cards: quick actions, engine status, current-folder stats, last
batch result, and recent activity. All data is pulled on refresh from the
engine instance, the Explorer's current scan, and the persistent history
store (utils.logger) - nothing here mutates state. The main window drives
refreshes when the page is shown, the folder changes, or a batch finishes.
"""

import customtkinter as ctk

from config import PALETTE
from ui.file_browser import format_size
from utils import logger

# How many jobs the recent-activity list shows.
RECENT_LIMIT = 5


class DashboardPanel(ctk.CTkFrame):
    """Overview cards for engine, folder, and batch history."""

    def __init__(self, master, engine, on_navigate=None,
                 files_provider=None, folder_provider=None,
                 update_info_provider=None):
        super().__init__(master, fg_color="transparent")
        self.engine = engine
        self._navigate = on_navigate or (lambda key: None)
        self._files = files_provider or (lambda: [])
        self._folder = folder_provider or (lambda: None)
        self._update_info = update_info_provider or (lambda: None)

        self._build()
        self.refresh()

    # --- construction ---------------------------------------------------------

    def _build(self):
        # Quick actions card.
        actions_card, actions_body = self._make_card(self, "Quick actions")
        buttons = ctk.CTkFrame(actions_body, fg_color="transparent")
        buttons.pack(anchor="w")
        explorer_button = ctk.CTkButton(
            buttons, text="Open File Explorer", width=150, height=32,
            corner_radius=8,
            fg_color=PALETTE["accent"], hover_color=PALETTE["accent_hover"],
            text_color=PALETTE["on_accent"],
            command=lambda: self._navigate("explorer"),
        )
        explorer_button.pack(side="left", padx=(0, 10))
        monitor_button = ctk.CTkButton(
            buttons, text="Open Monitor", width=150, height=32,
            corner_radius=8,
            fg_color=PALETTE["card"], hover_color=PALETTE["border"],
            text_color=PALETTE["text_muted"],
            command=lambda: self._navigate("monitor"),
        )
        monitor_button.pack(side="left")

        # Engine + folder cards side by side.
        row = ctk.CTkFrame(self, fg_color="transparent")
        row.pack(fill="x", pady=(12, 0))

        self.engine_card, self.engine_body = self._make_card(row, "Engine")
        self.engine_card.pack(side="left", fill="x", expand=True,
                              padx=(0, 12))

        self.folder_card, self.folder_body = self._make_card(row,
                                                             "Current folder")
        self.folder_card.pack(side="left", fill="x", expand=True)

        # Last batch card.
        self.batch_card, self.batch_body = self._make_card(self, "Last batch")
        self.batch_card.pack(fill="x", pady=(12, 0))

        # Recent activity card (expands to fill remaining space).
        self.activity_card = ctk.CTkFrame(self, fg_color=PALETTE["card"],
                                          corner_radius=10)
        self.activity_card.pack(fill="both", expand=True, pady=(12, 0))

        header = ctk.CTkFrame(self.activity_card, fg_color="transparent")
        header.pack(fill="x", padx=14, pady=(12, 4))
        ctk.CTkLabel(
            header, text="Recent activity", text_color=PALETTE["text"],
            font=("Segoe UI", 12),
        ).pack(side="left")
        view_all = ctk.CTkButton(
            header, text="View all", width=80, height=24, corner_radius=6,
            fg_color=PALETTE["card"], hover_color=PALETTE["border"],
            text_color=PALETTE["text_muted"],
            command=lambda: self._navigate("history"),
        )
        view_all.pack(side="right")

        self.activity_body = ctk.CTkFrame(self.activity_card,
                                          fg_color="transparent")
        self.activity_body.pack(fill="both", expand=True,
                                padx=14, pady=(0, 12))

    def _make_card(self, parent, title_text):
        """Create a titled card and return (card, body frame)."""
        card = ctk.CTkFrame(parent, fg_color=PALETTE["card"], corner_radius=10)
        ctk.CTkLabel(
            card, text=title_text, text_color=PALETTE["text"],
            font=("Segoe UI", 12),
        ).pack(anchor="w", padx=14, pady=(12, 4))
        body = ctk.CTkFrame(card, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=14, pady=(0, 12))
        return card, body

    # --- refresh ---------------------------------------------------------------

    def refresh(self):
        """Rebuild every card from current state. Never raises."""
        self._refresh_engine()
        self._refresh_folder()
        self._refresh_batch()
        self._refresh_activity()

    def _clear(self, body):
        for child in body.winfo_children():
            child.destroy()

    def _line(self, body, text, color=None, bold=False, font_size=11):
        ctk.CTkLabel(
            body, text=text, anchor="w", justify="left",
            text_color=color or PALETTE["text_muted"],
            font=("Segoe UI", font_size, "bold" if bold else "normal"),
        ).pack(fill="x", pady=1)

    def _refresh_engine(self):
        self._clear(self.engine_body)
        if self.engine.is_available():
            self._line(self.engine_body,
                       f"{self.engine.label} connected",
                       color=PALETTE["green"], bold=True)
            self._line(self.engine_body, f"Version {self.engine.get_version()}")
        else:
            self._line(self.engine_body, f"{self.engine.label} not found",
                       color=PALETTE["red"], bold=True)
            self._line(self.engine_body,
                       "Check the installation or use the header Update.")

        info = self._update_info()
        if info is None:
            self._line(self.engine_body,
                       "Updates: not checked yet (use the header check).")
        elif info.get("up_to_date") is True:
            self._line(self.engine_body, "Updates: up to date",
                       color=PALETTE["green"])
        elif info.get("up_to_date") is False:
            self._line(
                self.engine_body,
                f"Updates: {info.get('local_version')} -> "
                f"{info.get('latest_version')} available",
                color=PALETTE["yellow"],
            )
        else:
            self._line(self.engine_body, "Updates: check failed",
                       color=PALETTE["red"])

    def _refresh_folder(self):
        self._clear(self.folder_body)
        files = list(self._files() or [])
        folder = self._folder()
        if not files:
            self._line(self.folder_body,
                       "No folder selected.",
                       color=PALETTE["text_muted"])
            self._line(self.folder_body,
                       "Open the File Explorer and scan a folder.")
            return

        self._line(self.folder_body, str(folder), color=PALETTE["text"],
                   bold=True)
        total_size = sum(getattr(f, "size_bytes", 0) for f in files)
        self._line(self.folder_body,
                   f"{len(files)} files  |  {format_size(total_size)}")
        counts = {"image": 0, "video": 0, "other": 0}
        for f in files:
            counts[getattr(f, "kind", "other")] = (
                counts.get(getattr(f, "kind", "other"), 0) + 1
            )
        self._line(
            self.folder_body,
            f"{counts['image']} images  |  {counts['video']} videos  |  "
            f"{counts['other']} other",
        )

    def _refresh_batch(self):
        self._clear(self.batch_body)
        jobs = logger.get_processing_history()
        if not jobs:
            self._line(self.batch_body, "No batches run yet.", bold=True)
            self._line(self.batch_body,
                       "Run a batch on the Monitor page to see results here.")
            return

        job = jobs[0]
        counts = job.get("counts", {})
        state = "Cancelled" if job.get("cancelled") else "Finished"
        self._line(self.batch_body,
                   f"{job.get('finished', '?')}  -  {state}",
                   color=PALETTE["text"], bold=True)
        self._line(
            self.batch_body,
            f"{counts.get('completed', 0)} fixed  |  "
            f"{counts.get('skipped', 0)} skipped  |  "
            f"{counts.get('failed', 0)} failed  |  "
            f"{job.get('elapsed', 0)}s",
        )
        self._line(self.batch_body,
                   f"Tags: {job.get('source_tag')} -> "
                   f"{', '.join(job.get('destinations', []))}")

    def _refresh_activity(self):
        self._clear(self.activity_body)
        jobs = logger.get_processing_history()[:RECENT_LIMIT]
        if not jobs:
            self._line(self.activity_body,
                       "Nothing recorded yet - history builds as you run "
                       "batches.")
            return

        for job in jobs:
            counts = job.get("counts", {})
            state = "cancelled" if job.get("cancelled") else "finished"
            self._line(
                self.activity_body,
                f"{job.get('finished', '?')}   {state}   "
                f"{counts.get('completed', 0)} fixed, "
                f"{counts.get('skipped', 0)} skipped, "
                f"{counts.get('failed', 0)} failed",
                font_size=10,
            )