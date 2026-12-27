"""Main application window: header, sidebar, switchable pages, status bar.

Layout order (pack side effects matter): header on top, status bar on the
bottom, then the sidebar and page area share the middle. Frames are built
before buttons that reference them, so nothing dangles at startup.
"""

import queue
import sys
import threading

import customtkinter as ctk

from config import (
    APP_DIR,
    APP_NAME,
    DEFAULT_PAGE,
    NAV_ITEMS,
    PALETTE,
    PAGE_SUBTITLES,
    PAGE_TITLES,
    apply_theme,
)
from core.engines import create_engine
from ui.dashboard_panel import DashboardPanel
from ui.file_browser import FileBrowser
from ui.history_panel import HistoryPanel
from ui.metadata_panel import MetadataPanel
from ui.monitor_panel import MonitorPanel
from ui.settings_panel import SettingsPanel
from ui.sidebar import Sidebar
from utils import logger, telemetry
from utils.icons import bind_tk, clear_icon_cache, load_icon, unbind_tk
from utils.settings import load_settings, save_settings


class MainWindow(ctk.CTk):

    def __init__(self):
        super().__init__()

        # Icon photos must target this interpreter, not tkinter's default
        # root (which may belong to an earlier window). Stale cached CTkImages
        # from a previous window would not survive either.
        bind_tk(self)
        clear_icon_cache()

        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")

        self.title(APP_NAME)
        self.geometry("1100x700")
        self.minsize(850, 550)
        self.configure(fg_color=PALETTE["bg"])
        self._set_window_icon()

        # Thread-safe channel for worker -> UI updates.
        self.update_queue = queue.Queue()

        # Latest engine update-check result for the Dashboard engine card
        # (None until a check has run; the dashboard does no network itself).
        self._last_update_info = None

        self.selected_file = None

        # Persistent preferences drive the initial theme, scan default, and
        # the metadata engine selected in Settings.
        self.settings = load_settings()
        apply_theme(self.settings["appearance"])

        # The selected engine; all panels and core code use it through the
        # core.engines.MetadataEngine contract only.
        self.engine = create_engine(self.settings["metadata_engine"])

        # Route unexpected callback errors to the log and status bar.
        self.report_callback_exception = self._on_callback_error

        self.create_layout()
        self.bind_shortcuts()
        self.refresh_engine_status()

    def destroy(self):
        """Destroy the window and release the icon interpreter binding.

        Icons built after this would otherwise target a dead interpreter.
        """
        unbind_tk(self)
        super().destroy()

    def _set_window_icon(self):
        """Use the app logo for the title bar and taskbar.

        Without this, Tkinter shows its default feather icon. Windows uses
        iconbitmap with the bundled .ico; macOS uses iconphoto with the
        bundled PNG (iconbitmap is Windows-only). The assets are bundled,
        so the same paths work frozen (APP_DIR is the bundle directory).
        """
        try:
            if sys.platform == "win32":
                icon_path = APP_DIR / "assets" / "icons" / "logo.ico"
                if icon_path.exists():
                    self.iconbitmap(str(icon_path))
            else:
                import tkinter
                icon_path = APP_DIR / "assets" / "icons" / "logo.png"
                if icon_path.exists():
                    # iconphoto(True) ties the photo to the window, but keep
                    # our own reference so Tk can never garbage it.
                    photo = tkinter.PhotoImage(file=str(icon_path))
                    self._window_icon = photo
                    self.iconphoto(True, photo)
        except Exception:
            # A missing or unsupported icon must never block startup.
            pass

    # --- layout ---------------------------------------------------------------

    def create_layout(self):
        self.build_header()
        self.build_status_bar()
        self.build_sidebar()
        self.build_pages()
        self.show_page(DEFAULT_PAGE)

    def build_header(self):
        self.header = ctk.CTkFrame(self, fg_color=PALETTE["bg"], corner_radius=0)
        self.header.pack(fill="x", side="top")

        logo_image = load_icon("logo", PALETTE["accent"], 30)
        if logo_image is not None:
            self.logo_label = ctk.CTkLabel(self.header, image=logo_image, text="")
        else:
            # Fallback: amber rounded square with a glyph, as before.
            self.logo_label = ctk.CTkLabel(
                self.header,
                text="\u25a6",
                fg_color=PALETTE["accent"],
                text_color=PALETTE["on_accent"],
                corner_radius=6,
                width=30,
                height=30,
                font=("Segoe UI", 14, "bold"),
            )
        self.logo_label.pack(side="left", padx=(16, 8), pady=10)

        title = ctk.CTkLabel(
            self.header,
            text=APP_NAME,
            font=("Segoe UI", 15, "bold"),
            text_color=PALETTE["text"],
        )
        title.pack(side="left")

        # Small "up" button for update checks, far right.
        self.update_button = ctk.CTkButton(
            self.header,
            text="\u2191",
            width=30,
            height=26,
            command=self.check_for_updates,
            fg_color=PALETTE["card"],
            hover_color=PALETTE["border"],
            text_color=PALETTE["text_muted"],
        )
        self.update_button.pack(side="right", padx=(0, 8), pady=10)

        # "Update" action button: only packed when an update is available.
        self.update_action_button = ctk.CTkButton(
            self.header,
            text="Update",
            width=70,
            height=26,
            command=self._apply_update,
            fg_color=PALETTE["yellow"],
            hover_color="#dfb51e",
            text_color=PALETTE["on_accent"],
            font=("Segoe UI", 11, "bold"),
        )

        # Engine status badge: bordered frame with a label inside.
        self.status_badge = ctk.CTkFrame(
            self.header,
            fg_color="transparent",
            border_width=1,
            border_color=PALETTE["border"],
            corner_radius=6,
        )
        self.status_badge.pack(side="right", padx=(0, 12), pady=10)

        self.status_label = ctk.CTkLabel(
            self.status_badge,
            text="Checking engine...",
            text_color=PALETTE["text_muted"],
            font=("Segoe UI", 11),
        )
        self.status_label.pack(padx=10, pady=3)

    def build_status_bar(self):
        self.status_bar = ctk.CTkFrame(
            self, fg_color=PALETTE["sidebar"], corner_radius=0, height=30
        )
        self.status_bar.pack(fill="x", side="bottom")

        self.status_dot = ctk.CTkLabel(
            self.status_bar,
            text="\u25cf",
            text_color=PALETTE["green"],
            font=("Segoe UI", 10),
        )
        self.status_dot.pack(side="left", padx=(14, 4))

        self.status_bar_label = ctk.CTkLabel(
            self.status_bar,
            text="Ready",
            text_color=PALETTE["text_muted"],
            font=("Segoe UI", 11),
        )
        self.status_bar_label.pack(side="left")

        self.count_label = ctk.CTkLabel(
            self.status_bar,
            text="",
            text_color=PALETTE["text_muted"],
            font=("Segoe UI", 11),
        )
        self.count_label.pack(side="right", padx=14)

    def build_sidebar(self):
        self.sidebar = Sidebar(self, on_navigate=self.show_page)
        self.sidebar.pack(side="left", fill="y")

    def build_pages(self):
        self.pages_area = ctk.CTkFrame(self, fg_color=PALETTE["bg"])
        self.pages_area.pack(side="left", fill="both", expand=True, padx=18, pady=14)

        self.pages: dict[str, ctk.CTkFrame] = {}
        self.dashboard_panel = None
        self.file_browser = None
        self.metadata_panel = None
        self.monitor_panel = None
        self.history_panel = None
        self.settings_panel = None
        self._explorer_side = None

        keys = [key for key, _ in NAV_ITEMS] + ["settings"]
        for key in keys:
            page = ctk.CTkFrame(self.pages_area, fg_color="transparent")
            self.pages[key] = page

            heading = ctk.CTkLabel(
                page,
                text=PAGE_TITLES[key],
                font=("Segoe UI", 18, "bold"),
                text_color=PALETTE["text"],
                anchor="w",
            )
            heading.pack(fill="x", pady=(0, 2))

            subtitle = ctk.CTkLabel(
                page,
                text=PAGE_SUBTITLES[key],
                text_color=PALETTE["text_muted"],
                anchor="w",
            )
            subtitle.pack(fill="x", pady=(0, 12))

            body = ctk.CTkFrame(page, fg_color="transparent")
            body.pack(fill="both", expand=True)

            if key == "dashboard":
                self.dashboard_panel = DashboardPanel(
                    body,
                    self.engine,
                    on_navigate=self.show_page,
                    files_provider=(
                        lambda: self.file_browser.files
                        if self.file_browser else []
                    ),
                    folder_provider=(
                        lambda: self.file_browser.current_folder
                        if self.file_browser else None
                    ),
                    update_info_provider=lambda: self._last_update_info,
                )
                self.dashboard_panel.pack(fill="both", expand=True)
            elif key == "explorer":
                # File list on the left; the metadata preview is docked to
                # the right of the list (Preetthee request, post-C5).
                split = ctk.CTkFrame(body, fg_color="transparent")
                split.pack(fill="both", expand=True)

                self.file_browser = FileBrowser(
                    split,
                    on_file_selected=self._on_file_selected,
                    on_files_changed=self._on_files_changed,
                    on_view_change=self._on_view_change,
                    recursive_default=bool(self.settings.get("recursive_scan", False)),
                    view=str(self.settings.get("explorer_view", "list")),
                )
                self.file_browser.pack(side="left", fill="both", expand=True)

                # Fixed-width column; propagate off so the metadata panel
                # cannot widen it with long timestamps.
                self._explorer_side = ctk.CTkFrame(split, width=320,
                                                  fg_color="transparent")
                self._explorer_side.pack(side="right", fill="y")
                self._explorer_side.pack_propagate(False)
            elif key == "monitor":
                self.monitor_panel = MonitorPanel(
                    body,
                    self.engine,
                    files_provider=lambda: self.file_browser.files,
                    on_status=self.show_status,
                    on_job_finished=self._record_job,
                )
                self.monitor_panel.pack(fill="both", expand=True)
            elif key == "history":
                self.history_panel = HistoryPanel(body)
                self.history_panel.pack(fill="both", expand=True)
            elif key == "settings":
                self.settings_panel = SettingsPanel(
                    body,
                    on_theme_change=self._rebuild_ui,
                    on_engine_change=self._apply_engine_change,
                )
                self.settings_panel.pack(fill="both", expand=True)
            else:
                placeholder = ctk.CTkLabel(
                    body,
                    text="This section arrives in a later milestone.",
                    text_color=PALETTE["text_muted"],
                )
                placeholder.pack(pady=40)

        # One shared metadata panel, docked to the right of the file list on
        # the Explorer page. The former Metadata Viewer page was merged into
        # the Explorer in Phase C3, and moved beside the list post-C5.
        self.metadata_panel = MetadataPanel(self, self.engine, compact=True)

        # Keep the two backup checkboxes (Monitor and Settings) in sync.
        self.monitor_panel.on_backup_change = self.settings_panel.sync_backup
        self.settings_panel.on_backup_change = self.monitor_panel.sync_backup

    # --- navigation and status --------------------------------------------------

    def bind_shortcuts(self):
        """Ctrl+1..N switch pages; Ctrl+R triggers an update check."""
        for index, (key, _label) in enumerate(NAV_ITEMS, start=1):
            self.bind(f"<Control-{index}>", lambda _event, k=key: self.show_page(k))
        # Settings is pinned as the last sidebar button; reach it with the
        # shortcut one past the nav list (derived, so it tracks NAV_ITEMS).
        self.bind(f"<Control-{len(NAV_ITEMS) + 1}>",
                  lambda _event: self.show_page("settings"))
        self.bind("<Control-Key-r>", lambda _event: self.check_for_updates())

    def _rebuild_ui(self):
        """Destroy every widget and rebuild with the current palette.

        Used after a theme switch: widget colors are captured at build time,
        so rebuilding is the reliable way to apply a new palette. The saved
        settings survive; transient state (selection, in-flight panels) is
        reset. The engine instance itself persists unless _apply_engine_change
        swapped it before calling this.
        """
        for child in self.winfo_children():
            child.destroy()

        clear_icon_cache()
        self.update_queue = queue.Queue()
        self._last_update_info = None
        self.selected_file = None
        self.dashboard_panel = None
        self.file_browser = None
        self.metadata_panel = None
        self.monitor_panel = None
        self.history_panel = None
        self.settings_panel = None
        self._explorer_side = None

        self.settings = load_settings()
        apply_theme(self.settings["appearance"])

        self.create_layout()
        self.refresh_engine_status()

    def _apply_engine_change(self):
        """The Settings page changed the engine: swap it in, then rebuild.

        Panels capture the engine at build time, so a rebuild is required
        for the new engine to be used everywhere.
        """
        settings = load_settings()
        if settings["metadata_engine"] != self.engine.name:
            self.engine = create_engine(settings["metadata_engine"])
            logger.info("Metadata engine switched to %s", self.engine.name)
        self._rebuild_ui()

    def _on_callback_error(self, exc_type, exc_value, exc_tb):
        """Global handler: log the traceback, surface a short status message."""
        import traceback

        logger.error(
            "Unhandled UI error: %s\n%s",
            exc_value,
            "".join(traceback.format_exception(exc_type, exc_value, exc_tb)),
        )
        telemetry.capture_exception((exc_type, exc_value, exc_tb))
        try:
            self.show_status(f"Error: {exc_value}", PALETTE["red"])
        except Exception:
            pass  # window may be tearing down; never raise from here

    def show_page(self, key):
        for page in self.pages.values():
            page.pack_forget()
        self.pages[key].pack(fill="both", expand=True)
        self.sidebar._select(key)
        self._place_metadata_panel(key)
        if key == "dashboard" and self.dashboard_panel is not None:
            self.dashboard_panel.refresh()

    def _place_metadata_panel(self, key):
        """Dock the shared metadata panel to the right of the Explorer list."""
        self.metadata_panel.pack_forget()
        if key == "explorer" and self._explorer_side is not None:
            self.metadata_panel.pack(fill="both", expand=True,
                                     in_=self._explorer_side)

    def show_status(self, message, color=None):
        """Update the bottom-bar status text."""
        self.status_bar_label.configure(
            text=message, text_color=color or PALETTE["text_muted"]
        )

    def _on_files_changed(self, count):
        self.count_label.configure(text=f"{count} files detected")
        self.show_status("Ready")
        if self.dashboard_panel is not None:
            self.dashboard_panel.refresh()

    def _on_view_change(self, mode):
        """The Explorer view mode changed: persist it for the next launch."""
        self.settings["explorer_view"] = mode
        save_settings({"explorer_view": mode})

    def _on_file_selected(self, file_info):
        self.selected_file = file_info
        if self.metadata_panel is not None:
            self.metadata_panel.show_file(file_info)
        self.show_status(f"Selected {file_info.name}")

    def _record_job(self, summary: dict):
        """Persist a finished batch summary so the History page can show it."""
        record = logger.record_result({
            "source_tag": summary.get("source_tag"),
            "destinations": summary.get("destinations", []),
            "total": summary.get("total", 0),
            "processed": summary.get("processed", 0),
            "counts": summary.get("counts", {}),
            "cancelled": summary.get("cancelled", False),
            "elapsed": summary.get("elapsed", 0),
            "files": summary.get("files", []),
        })
        # Keep an open History page in sync.
        if self.history_panel is not None:
            self.history_panel.refresh()
        # Keep an open Dashboard in sync.
        if self.dashboard_panel is not None:
            self.dashboard_panel.refresh()
        logger.info("Job %s recorded", record.get("id"))

    # --- Engine status and updates ---------------------------------------------

    def refresh_engine_status(self):
        """Show the selected engine's availability and version in the badge."""
        if self.engine.is_available():
            version = self.engine.get_version()
            self.status_badge.configure(border_color=PALETTE["green"])
            self.status_label.configure(
                text=f"{self.engine.label} connected | Version {version}",
                text_color=PALETTE["green"],
            )
        else:
            self.status_badge.configure(border_color=PALETTE["red"])
            self.status_label.configure(
                text=f"{self.engine.label} not found",
                text_color=PALETTE["red"],
            )

    def check_for_updates(self):
        """Start an update check on a worker thread so the UI stays responsive."""
        self.update_button.configure(state="disabled", text="...")
        self.status_badge.configure(border_color=PALETTE["yellow"])
        self.status_label.configure(
            text="Checking for updates...",
            text_color=PALETTE["yellow"],
        )

        worker = threading.Thread(
            target=self._check_for_updates_worker,
            daemon=True,
        )
        worker.start()

        self._poll_update_queue()

    def _check_for_updates_worker(self):
        """Runs on the worker thread: does the network call, then hands off."""
        result = self.engine.check_for_update()
        self.update_queue.put(result)

    def _poll_update_queue(self):
        """Runs on the UI thread: collects worker results and updates widgets."""
        try:
            result = self.update_queue.get_nowait()
        except queue.Empty:
            # Nothing ready yet; check again shortly (unless closing down).
            if self.winfo_exists():
                self.after(150, self._poll_update_queue)
            return

        self.update_button.configure(state="normal", text="\u2191")

        # Remember the check outcome for the Dashboard engine card.
        if result.get("kind") != "update_result":
            self._last_update_info = result

        # In-app update outcome (put by _apply_update_worker).
        if result.get("kind") == "update_result":
            outcome = result.get("outcome", {})
            self.update_action_button.configure(state="normal", text="Update")
            if outcome.get("ok"):
                self._hide_update_action()
                self.status_badge.configure(border_color=PALETTE["green"])
                self.status_label.configure(
                    text=(f"{self.engine.label} connected | "
                          f"Version {self.engine.get_version()} \u2713"),
                    text_color=PALETTE["green"],
                )
                self.show_status(outcome.get("message", "Update installed."))
            else:
                self.status_badge.configure(border_color=PALETTE["red"])
                self.status_label.configure(
                    text=f"Update failed: {outcome.get('message', 'unknown error')}",
                    text_color=PALETTE["red"],
                )
                self.show_status(outcome.get("message", "Update failed."),
                                 PALETTE["red"])
            return

        if result["up_to_date"] is True:
            self._hide_update_action()
            self.status_badge.configure(border_color=PALETTE["green"])
            self.status_label.configure(
                text=f"{self.engine.label} connected | Version {result['local_version']} \u2713",
                text_color=PALETTE["green"],
            )
        elif result["up_to_date"] is False:
            self._show_update_action()
            self.status_badge.configure(border_color=PALETTE["yellow"])
            self.status_label.configure(
                text=f"Update available: {result['local_version']} \u2192 {result['latest_version']}",
                text_color=PALETTE["yellow"],
            )
        else:
            self._hide_update_action()
            self.status_badge.configure(border_color=PALETTE["border"])
            self.status_label.configure(
                text="Update check failed",
                text_color=PALETTE["red"],
            )

    # --- in-app engine update ---------------------------------------------------

    def _show_update_action(self):
        """Reveal the Update button (packed left of the check button)."""
        self.update_action_button.pack(side="right", padx=(0, 8), pady=10,
                                       before=self.update_button)

    def _hide_update_action(self):
        try:
            self.update_action_button.pack_forget()
        except Exception:
            pass

    def _apply_update(self):
        """Download and install the engine update on a worker thread."""
        self.update_action_button.configure(state="disabled", text="...")
        self.status_badge.configure(border_color=PALETTE["yellow"])
        self.status_label.configure(
            text=f"Updating {self.engine.label}...",
            text_color=PALETTE["yellow"],
        )
        worker = threading.Thread(
            target=self._apply_update_worker, daemon=True,
        )
        worker.start()
        self._poll_update_queue()

    def _apply_update_worker(self):
        outcome = self.engine.update_executable()
        self.update_queue.put({"kind": "update_result", "outcome": outcome})