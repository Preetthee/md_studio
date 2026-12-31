"""Dashboard page: at-a-glance overview and quick actions (Phase C5).

Read-only cards: quick actions, engine status, current-folder stats, last
batch result, and recent activity. All data is pulled on refresh from the
engine instance, the Explorer's current scan, and the persistent history
store (utils.logger) - nothing here mutates state. The main window drives
refreshes when the page is shown, the folder changes, or a batch finishes.

Restyle: Material 3 Expressive "Charcoal & Amber" tonal cards, amber
overlines, pill action buttons and tonal icon discs matching the Kotlin v2
Android dashboard language. Each card refreshes independently so one bad
data source can never take the whole page (or app) down.
"""

import customtkinter as ctk

from config import PALETTE
from ui.file_browser import format_size
from ui.theme import (
    RADIUS_LG,
    RADIUS_MD,
    button,
    card,
    chip,
    font,
    icon_disc,
    label,
    mix,
    overline,
    tinted_card,
)
from utils import logger, telemetry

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
        # Hero card: brand, purpose and the two primary destinations.
        hero = tinted_card(self, "primary_container", corner_radius=28)
        hero.pack(fill="x", pady=(0, 14))

        hero_icon = icon_disc(
            hero, "logo", PALETTE["on_primary"], size=54,
            bg_key="primary", icon_size=30, fallback="\u25a6",
        )
        hero_icon.pack(side="left", padx=(20, 14), pady=18)

        hero_text = ctk.CTkFrame(hero, fg_color="transparent")
        hero_text.pack(side="left", fill="x", expand=True, pady=16)

        overline(hero_text, "MD Studio", color=PALETTE["primary"]).pack(anchor="w")
        label(
            hero_text, "Fix wrong photo and video dates",
            size=20, weight="bold", color=PALETTE["on_primary_container"],
            anchor="w",
        ).pack(anchor="w", pady=(2, 2))
        label(
            hero_text,
            "Compare embedded timestamps with the filesystem and write the "
            "right values back, with backups.",
            size=11, color=mix(PALETTE["on_primary_container"],
                               PALETTE["primary_container"], 0.72),
            anchor="w", justify="left",
        ).pack(anchor="w")

        buttons = ctk.CTkFrame(hero, fg_color="transparent")
        buttons.pack(side="right", padx=(12, 20), pady=18)

        button(
            buttons, "Open File Explorer", kind="primary", height=40,
            width=170, command=lambda: self._navigate("explorer"),
        ).pack(side="left", padx=(0, 8))
        button(
            buttons, "Open Monitor", kind="tonal", height=40, width=140,
            command=lambda: self._navigate("monitor"),
        ).pack(side="left")

        # Engine + folder cards side by side.
        row = ctk.CTkFrame(self, fg_color="transparent")
        row.pack(fill="x", pady=(0, 14))

        self.engine_card, self.engine_body = self._make_card(
            row, "Engine", icon_name="monitor")
        self.engine_card.pack(side="left", fill="x", expand=True, padx=(0, 14))

        self.folder_card, self.folder_body = self._make_card(
            row, "Current folder", icon_name="explorer")
        self.folder_card.pack(side="left", fill="x", expand=True)

        # Last batch card.
        self.batch_card, self.batch_body = self._make_card(
            self, "Last batch", icon_name="history")
        self.batch_card.pack(fill="x", pady=(0, 14))

        # Recent activity card (expands to fill remaining space).
        self.activity_card, body = self._make_card_body(
            self, "Recent activity", icon_name="dashboard")
        self.activity_card.pack(fill="both", expand=True)

        view_all = button(
            body, "View all", kind="ghost", height=30, width=84,
            command=lambda: self._navigate("history"),
        )
        view_all.pack(side="right", anchor="n")

        self.activity_body = ctk.CTkFrame(body, fg_color="transparent")
        self.activity_body.pack(side="left", fill="both", expand=True)

    def _make_card(self, parent, title_text, icon_name=None, **kwargs):
        """Create a titled card and return (card, body frame)."""
        card_frame, header, body = self._card_shell(parent, title_text, icon_name)
        return card_frame, body

    def _make_card_body(self, parent, title_text, icon_name=None):
        card_frame, header, body = self._card_shell(parent, title_text, icon_name)
        # Repack the body as a horizontal row so a trailing action can sit
        # beside the content (Recent activity's View all button).
        body.pack_forget()
        outer = ctk.CTkFrame(card_frame, fg_color="transparent")
        outer.pack(fill="both", expand=True, padx=16, pady=(0, 14))
        inner = ctk.CTkFrame(outer, fg_color="transparent")
        inner.pack(side="left", fill="both", expand=True)
        return card_frame, inner

    def _card_shell(self, parent, title_text, icon_name=None):
        card_frame = card(parent, corner_radius=RADIUS_LG)
        header = ctk.CTkFrame(card_frame, fg_color="transparent")
        header.pack(fill="x", padx=16, pady=(14, 8))
        if icon_name:
            icon_disc(
                header, icon_name, PALETTE["primary"], size=34,
                bg_key="primary_container", icon_size=18,
            ).pack(side="left", padx=(0, 10))
        overline(header, title_text).pack(side="left")
        body = ctk.CTkFrame(card_frame, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=16, pady=(0, 14))
        return card_frame, header, body

    # --- refresh ---------------------------------------------------------------

    def refresh(self):
        """Rebuild every card from current state. Never raises."""
        for name, fn in (
            ("engine", self._refresh_engine),
            ("folder", self._refresh_folder),
            ("batch", self._refresh_batch),
            ("activity", self._refresh_activity),
        ):
            try:
                fn()
            except Exception as exc:
                telemetry.capture_exception(exc)
                logger.error("Dashboard %s card refresh failed: %s", name, exc)
                try:
                    self._clear(getattr(self, f"{name}_body"))
                    self._line(getattr(self, f"{name}_body"),
                               "This card could not be loaded.", color=PALETTE["red"])
                except Exception:
                    pass

    def _clear(self, body):
        for child in body.winfo_children():
            child.destroy()

    def _line(self, body, text, color=None, bold=False, font_size=11):
        ctk.CTkLabel(
            body, text=text, anchor="w", justify="left",
            text_color=color or PALETTE["text_muted"],
            font=font(font_size, "bold" if bold else "normal"),
        ).pack(fill="x", pady=1)

    def _refresh_engine(self):
        self._clear(self.engine_body)
        try:
            available = bool(self.engine.is_available())
            version = self.engine.get_version() if available else ""
        except Exception as exc:
            telemetry.capture_exception(exc)
            logger.error("Dashboard engine status failed: %s", exc)
            available, version = False, ""

        if available:
            state_row = ctk.CTkFrame(self.engine_body, fg_color="transparent")
            state_row.pack(fill="x", pady=(0, 4))
            ctk.CTkLabel(state_row, text="\u25cf", text_color=PALETTE["green"],
                         font=font(9), width=14).pack(side="left")
            self._line(state_row, f"{self.engine.label} connected",
                       color=PALETTE["green"], bold=True, font_size=12)
            self._line(self.engine_body, f"Version {version}")
        else:
            state_row = ctk.CTkFrame(self.engine_body, fg_color="transparent")
            state_row.pack(fill="x", pady=(0, 4))
            ctk.CTkLabel(state_row, text="\u25cf", text_color=PALETTE["red"],
                         font=font(9), width=14).pack(side="left")
            self._line(state_row, f"{self.engine.label} not found",
                       color=PALETTE["red"], bold=True, font_size=12)
            self._line(self.engine_body,
                       "Check the installation or use the header Update.")

        info = self._update_info()
        if not isinstance(info, dict):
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
            self._line(self.folder_body, "No folder selected.",
                       color=PALETTE["text"], bold=True, font_size=12)
            self._line(self.folder_body,
                       "Open the File Explorer and scan a folder.")
            return

        self._line(self.folder_body, str(folder), color=PALETTE["text"],
                   bold=True, font_size=12)
        total_size = sum(getattr(f, "size_bytes", 0) for f in files)
        self._line(self.folder_body,
                   f"{len(files)} files  |  {format_size(total_size)}")
        counts = {"image": 0, "video": 0, "other": 0}
        for f in files:
            kind = getattr(f, "kind", "other")
            counts[kind] = counts.get(kind, 0) + 1

        chips = ctk.CTkFrame(self.folder_body, fg_color="transparent")
        chips.pack(anchor="w", pady=(8, 0))
        chip(chips, f"{counts['image']} images", PALETTE["primary"],
             background=PALETTE["surface_low"]).pack(side="left", padx=(0, 6))
        chip(chips, f"{counts['video']} videos", PALETTE["secondary"],
             background=PALETTE["surface_low"]).pack(side="left", padx=(0, 6))
        chip(chips, f"{counts['other']} other", PALETTE["text_muted"],
             background=PALETTE["surface_low"]).pack(side="left")

    def _refresh_batch(self):
        self._clear(self.batch_body)
        jobs = logger.get_processing_history()
        if not jobs:
            self._line(self.batch_body, "No batches run yet.", bold=True,
                       color=PALETTE["text"], font_size=12)
            self._line(self.batch_body,
                       "Run a batch on the Monitor page to see results here.")
            return

        job = jobs[0] if isinstance(jobs[0], dict) else {}
        counts = job.get("counts")
        if not isinstance(counts, dict):
            counts = {}
        cancelled = bool(job.get("cancelled"))
        state = "Cancelled" if cancelled else "Finished"
        state_color = PALETTE["yellow"] if cancelled else PALETTE["green"]

        top = ctk.CTkFrame(self.batch_body, fg_color="transparent")
        top.pack(fill="x")
        label(top, f"{job.get('finished', '?')}  \u00b7  {state}",
              size=12, weight="bold", color=PALETTE["text"],
              anchor="w").pack(side="left")
        chip(top, f"{counts.get('completed', 0)} fixed", PALETTE["green"],
             background=PALETTE["surface_low"]).pack(side="left", padx=(10, 4))
        chip(top, f"{counts.get('skipped', 0)} skipped", PALETTE["yellow"],
             background=PALETTE["surface_low"]).pack(side="left", padx=(0, 4))
        chip(top, f"{counts.get('failed', 0)} failed", PALETTE["red"],
             background=PALETTE["surface_low"]).pack(side="left", padx=(0, 4))
        chip(top, f"{job.get('elapsed', 0)}s", state_color,
             background=PALETTE["surface_low"]).pack(side="left")

        destinations = job.get("destinations")
        if not isinstance(destinations, (list, tuple)):
            destinations = []
        self._line(
            self.batch_body,
            f"Tags: {job.get('source_tag')} -> {', '.join(map(str, destinations))}",
            font_size=10,
        )

    def _refresh_activity(self):
        self._clear(self.activity_body)
        jobs = logger.get_processing_history()[:RECENT_LIMIT]
        if not jobs:
            self._line(self.activity_body,
                       "Nothing recorded yet - history builds as you run "
                       "batches.")
            return

        for index, job in enumerate(jobs):
            if not isinstance(job, dict):
                continue
            counts = job.get("counts")
            if not isinstance(counts, dict):
                counts = {}
            cancelled = bool(job.get("cancelled"))
            state = "cancelled" if cancelled else "finished"
            color = PALETTE["yellow"] if cancelled else PALETTE["green"]

            row = ctk.CTkFrame(
                self.activity_body, fg_color=PALETTE["surface_high"],
                corner_radius=RADIUS_MD,
            )
            row.pack(fill="x", pady=(0 if index == 0 else 6, 0))

            ctk.CTkLabel(row, text="\u25cf", text_color=color,
                         font=font(9), width=16).pack(side="left", anchor="n",
                                                      padx=(12, 4),
                                                      pady=(14, 0))
            text_col = ctk.CTkFrame(row, fg_color="transparent")
            text_col.pack(side="left", fill="x", expand=True, pady=8)
            label(
                text_col,
                f"{job.get('finished', '?')}   {state}",
                size=11, weight="bold", color=PALETTE["text"], anchor="w",
            ).pack(anchor="w")
            label(
                text_col,
                f"{counts.get('completed', 0)} fixed, "
                f"{counts.get('skipped', 0)} skipped, "
                f"{counts.get('failed', 0)} failed",
                size=10, color=PALETTE["text_muted"], anchor="w",
            ).pack(anchor="w")

            chip(row, state, color, background=PALETTE["surface_high"]).pack(
                side="right", padx=10)
