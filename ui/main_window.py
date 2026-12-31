"""Main application window: navigation drawer, large app bar, pages, status.

Rebuilt for the Material 3 Expressive "Charcoal & Amber" desktop look that
matches the Kotlin v2 Android app: a full-height navigation drawer on the
left, an expressive top app bar carrying the current page title/subtitle
and engine status, tonal cards inside each page, and a slim status bar.

Layout order (pack side effects matter): sidebar on the left first, then
inside the content column the header on top, status bar at the bottom and
the page area filling the rest. Frames are built before buttons that
reference them, so nothing dangles at startup.
"""

import queue
import sys
import threading
from tkinter import messagebox

import customtkinter as ctk

from config import (
    APP_DIR,
    APP_NAME,
    DEFAULT_PAGE,
    NAV_ITEMS,
    PAGE_SUBTITLES,
    PAGE_TITLES,
    PALETTE,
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
from ui.theme import (
    RADIUS_LG,
    button,
    card,
    font,
    icon_disc,
    label,
    overline,
)
from utils import logger, telemetry
from utils.icons import bind_tk, clear_icon_cache, unbind_tk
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

        # Persistent preferences drive the initial theme, scan default, and
        # the metadata engine selected in Settings. Never let a bad
        # settings/engine setup abort startup: fall back to defaults and
        # report the failure to Sentry.
        try:
            self.settings = load_settings()
        except Exception as exc:
            telemetry.capture_exception(exc)
            logger.error("Could not load settings: %s", exc)
            self.settings = {"appearance": "dark", "metadata_engine": "exiftool",
                             "recursive_scan": False, "backup_before_write": True,
                             "explorer_view": "list"}
        apply_theme(self.settings.get("appearance", "dark"))

        try:
            self.engine = create_engine(self.settings["metadata_engine"])
        except Exception as exc:
            telemetry.capture_exception(exc)
            logger.error("Could not create metadata engine: %s", exc)
            self.engine = create_engine("builtin")

        self.title(APP_NAME)
        self.geometry("1180x760")
        self.minsize(960, 620)
        self.configure(fg_color=PALETTE["bg"])
        self._set_window_icon()

        # Thread-safe channel for worker -> UI updates.
        self.update_queue = queue.Queue()

        # Latest engine update-check result for the Dashboard engine card
        # (None until a check has run; the dashboard does no network itself).
        self._last_update_info = None

        self.selected_file = None
        self.current_page = DEFAULT_PAGE

        # Route unexpected callback errors to the log, Sentry and status bar.
        self.report_callback_exception = self._on_callback_error

        self.create_layout()
        self.bind_shortcuts()
        self.refresh_engine_status()

    def destroy(self):
        """Destroy the window and release the icon interpreter binding.

        Icons built after this would otherwise target a dead interpreter.
        """
        try:
            unbind_tk(self)
        except Exception:
            pass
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
        self.build_sidebar()
        self.content = ctk.CTkFrame(self, fg_color=PALETTE["bg"],
                                    corner_radius=0)
        self.content.pack(side="left", fill="both", expand=True)

        self.build_header()
        self.build_status_bar()
        self.build_pages()
        self.show_page(self.current_page if self.current_page in self.pages
                       else DEFAULT_PAGE)

    def build_sidebar(self):
        self.sidebar = Sidebar(self, on_navigate=self.show_page)
        self.sidebar.pack(side="left", fill="y")

    def build_header(self):
        self.header = ctk.CTkFrame(self.content, fg_color=PALETTE["bg"],
                                   corner_radius=0, height=86)
        self.header.pack(fill="x", side="top", padx=24, pady=(16, 10))
        self.header.pack_propagate(False)

        title_col = ctk.CTkFrame(self.header, fg_color="transparent")
        title_col.pack(side="left", anchor="w")

        self.page_title_label = ctk.CTkLabel(
            title_col,
            text=PAGE_TITLES.get(self.current_page, APP_NAME),
            font=font(27, "bold"),
            text_color=PALETTE["text"],
            anchor="w",
        )
        self.page_title_label.pack(anchor="w")

        self.page_subtitle_label = ctk.CTkLabel(
            title_col,
            text=PAGE_SUBTITLES.get(self.current_page, ""),
            font=font(12),
            text_color=PALETTE["text_muted"],
            anchor="w",
        )
        self.page_subtitle_label.pack(anchor="w", pady=(2, 0))

        # Small "up" button for update checks, far right.
        self.update_button = ctk.CTkButton(
            self.header,
            text="\u2191",
            width=38,
            height=38,
            corner_radius=19,
            command=self.check_for_updates,
            fg_color=PALETTE["surface_high"],
            hover_color=PALETTE["surface_highest"],
            text_color=PALETTE["text_muted"],
            font=font(14, "bold"),
        )
        self.update_button.pack(side="right", padx=(8, 0))

        # "Update" action button: only packed when an update is available.
        self.update_action_button = button(
            self.header, "Update", command=self._apply_update, kind="warn",
            width=92, height=38,
        )

        # Engine status badge: tonal pill with a colored status dot.
        self.status_badge = ctk.CTkFrame(
            self.header,
            fg_color=PALETTE["surface_low"],
            border_width=1,
            border_color=PALETTE["outline_variant"],
            corner_radius=19,
            height=38,
        )
        self.status_badge.pack(side="right", pady=0)
        self.status_badge.pack_propagate(False)

        self.status_dot = ctk.CTkLabel(
            self.status_badge,
            text="\u25cf",
            text_color=PALETTE["yellow"],
            font=font(9),
            width=14,
        )
        self.status_dot.pack(side="left", padx=(12, 0))

        self.status_label = ctk.CTkLabel(
            self.status_badge,
            text="Checking engine...",
            text_color=PALETTE["text_muted"],
            font=font(11, "bold"),
        )
        self.status_label.pack(side="left", padx=(4, 12))

    def _style_engine_badge(self, text: str, color: str):
        """Recolor the header engine pill (dot, outline and label)."""
        try:
            self.status_badge.configure(border_color=color)
            self.status_dot.configure(text_color=color)
            self.status_label.configure(text=text, text_color=color)
            # Fit the pill to the text while keeping room for the dot.
            self.status_badge.configure(width=max(120, 38 + 7 * len(text)))
        except Exception:
            pass

    def build_status_bar(self):
        self.status_divider = ctk.CTkFrame(
            self.content, height=1, fg_color=PALETTE["outline_variant"],
            corner_radius=0,
        )
        self.status_divider.pack(fill="x", side="bottom")
        self.status_divider.pack_propagate(False)

        self.status_bar = ctk.CTkFrame(
            self.content, fg_color=PALETTE["surface_lowest"],
            corner_radius=0, height=32,
        )
        self.status_bar.pack(fill="x", side="bottom")
        self.status_bar.pack_propagate(False)

        self.status_dot = getattr(self, "status_dot", None)
        self.bar_dot = ctk.CTkLabel(
            self.status_bar,
            text="\u25cf",
            text_color=PALETTE["green"],
            font=font(8),
            width=12,
        )
        self.bar_dot.pack(side="left", padx=(24, 2))

        self.status_bar_label = ctk.CTkLabel(
            self.status_bar,
            text="Ready",
            text_color=PALETTE["text_muted"],
            font=font(11),
        )
        self.status_bar_label.pack(side="left")

        self.count_label = ctk.CTkLabel(
            self.status_bar,
            text="",
            text_color=PALETTE["text_muted"],
            font=font(11, "bold"),
        )
        self.count_label.pack(side="right", padx=24)

    def build_pages(self):
        self.pages_area = ctk.CTkFrame(self.content, fg_color=PALETTE["bg"],
                                       corner_radius=0)
        self.pages_area.pack(side="top", fill="both", expand=True,
                             padx=24, pady=(0, 16))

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

            body = ctk.CTkFrame(page, fg_color="transparent")
            body.pack(fill="both", expand=True)

            # A failure while constructing one page must not take the whole
            # app down: report it and show a recoverable error card there.
            try:
                self._build_page_body(key, body)
            except Exception as exc:
                telemetry.capture_exception(exc)
                logger.error("Could not build the %s page: %s", key, exc)
                self._build_error_state(body, exc)

        # One shared metadata panel, docked to the right of the file list on
        # the Explorer page. The former Metadata Viewer page was merged into
        # the Explorer in Phase C3, and moved beside the list post-C5.
        try:
            meta_parent = (
                self._explorer_side if self._explorer_side is not None else self
            )
            self.metadata_panel = MetadataPanel(
                meta_parent, self.engine, compact=True)
        except Exception as exc:
            telemetry.capture_exception(exc)
            logger.error("Could not build the metadata panel: %s", exc)
            self.metadata_panel = None

        # Keep the two backup controls (Monitor and Settings) in sync.
        if self.monitor_panel is not None and self.settings_panel is not None:
            self.monitor_panel.on_backup_change = self.settings_panel.sync_backup
            self.settings_panel.on_backup_change = self.monitor_panel.sync_backup

    def _build_page_body(self, key, body):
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
            self._explorer_side = ctk.CTkFrame(split, width=344,
                                              fg_color="transparent")
            self._explorer_side.pack(side="right", fill="y", padx=(14, 0))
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

    def _build_error_state(self, body, exc):
        """Friendly fallback card for a page whose panel failed to build."""
        try:
            for child in body.winfo_children():
                child.destroy()
            holder = card(body, corner_radius=RADIUS_LG)
            holder.pack(fill="both", expand=True)
            inner = ctk.CTkFrame(holder, fg_color="transparent")
            inner.place(relx=0.5, rely=0.42, anchor="center")
            icon_disc(
                inner, "settings", PALETTE["red"], size=64,
                bg_key="error_container", icon_size=30,
                fallback="!",
            ).pack(pady=(0, 12))
            overline(inner, "Section unavailable",
                     color=PALETTE["red"]).pack()
            label(
                inner,
                "This page could not be loaded. The rest of MD Studio "
                "still works.",
                size=12, color=PALETTE["text"], justify="center",
            ).pack(pady=(6, 2))
            label(inner, str(exc), size=10,
                  color=PALETTE["text_muted"], justify="center").pack()
            button(
                inner, "Reload interface", kind="tonal", height=38, width=160,
                command=self._rebuild_ui,
            ).pack(pady=(14, 0))
        except Exception:
            pass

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
        swapped it before calling this. If a rebuild fails, the window falls
        back to the dark palette once and reports the error to Sentry instead
        of dying inside a Tk callback.
        """
        self._rebuild_ui_attempt(revert_theme=False)

    def _rebuild_ui_attempt(self, revert_theme: bool):
        try:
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
            if revert_theme:
                self.settings["appearance"] = "dark"
                save_settings({"appearance": "dark"})
            apply_theme(self.settings["appearance"])
            self.configure(fg_color=PALETTE["bg"])

            self.create_layout()
            self.refresh_engine_status()
        except Exception as exc:
            telemetry.capture_exception(exc)
            logger.error("UI rebuild failed: %s", exc)
            if not revert_theme:
                self._rebuild_ui_attempt(revert_theme=True)
            else:
                try:
                    messagebox.showerror(
                        APP_NAME,
                        "The interface could not be rebuilt.\n"
                        "Restart MD Studio; the error was reported.",
                    )
                except Exception:
                    pass

    def _apply_engine_change(self):
        """The Settings page changed the engine: swap it in, then rebuild.

        Panels capture the engine at build time, so a rebuild is required
        for the new engine to be used everywhere.
        """
        try:
            settings = load_settings()
            if settings["metadata_engine"] != self.engine.name:
                self.engine = create_engine(settings["metadata_engine"])
                logger.info("Metadata engine switched to %s", self.engine.name)
        except Exception as exc:
            telemetry.capture_exception(exc)
            logger.error("Could not switch metadata engine: %s", exc)
            self.show_status(f"Could not switch engine: {exc}", PALETTE["red"])
        self._rebuild_ui()

    def _on_callback_error(self, exc_type, exc_value, exc_tb):
        """Global handler: log the traceback, surface a short status message."""
        import traceback

        try:
            logger.error(
                "Unhandled UI error: %s\n%s",
                exc_value,
                "".join(traceback.format_exception(exc_type, exc_value, exc_tb)),
            )
        except Exception:
            pass
        telemetry.capture_exception((exc_type, exc_value, exc_tb))
        try:
            # UI errors are rare; make sure the event leaves the process.
            telemetry.flush(timeout=1.0)
        except Exception:
            pass
        try:
            self.show_status(f"Error: {exc_value}", PALETTE["red"])
        except Exception:
            pass  # window may be tearing down; never raise from here

    def show_page(self, key):
        if not self.pages:
            return
        if key not in self.pages:
            key = DEFAULT_PAGE
        if key not in self.pages:
            key = next(iter(self.pages))
        self.current_page = key
        for page in self.pages.values():
            try:
                page.pack_forget()
            except Exception:
                pass
        self.pages[key].pack(fill="both", expand=True)
        try:
            self.sidebar._select(key)
        except Exception:
            pass
        self._place_metadata_panel(key)
        try:
            self.page_title_label.configure(text=PAGE_TITLES.get(key, APP_NAME))
            self.page_subtitle_label.configure(text=PAGE_SUBTITLES.get(key, ""))
        except Exception:
            pass
        if key == "dashboard" and self.dashboard_panel is not None:
            try:
                self.dashboard_panel.refresh()
            except Exception as exc:
                telemetry.capture_exception(exc)
                logger.error("Dashboard refresh failed: %s", exc)

    def _place_metadata_panel(self, key):
        """Dock the shared metadata panel to the right of the Explorer list."""
        if self.metadata_panel is None:
            return
        try:
            self.metadata_panel.pack_forget()
            if key == "explorer" and self._explorer_side is not None:
                self.metadata_panel.pack(fill="both", expand=True,
                                         in_=self._explorer_side)
        except Exception:
            pass

    def show_status(self, message, color=None):
        """Update the bottom-bar status text and dot."""
        try:
            self.status_bar_label.configure(
                text=message, text_color=color or PALETTE["text_muted"]
            )
            self.bar_dot.configure(text_color=color or PALETTE["green"])
        except Exception:
            pass

    def _on_files_changed(self, count):
        try:
            self.count_label.configure(
                text=f"{count} file{'s' if count != 1 else ''}")
        except Exception:
            pass
        self.show_status("Ready")
        if self.dashboard_panel is not None:
            try:
                self.dashboard_panel.refresh()
            except Exception as exc:
                telemetry.capture_exception(exc)

    def _on_view_change(self, mode):
        """The Explorer view mode changed: persist it for the next launch."""
        try:
            self.settings["explorer_view"] = mode
            save_settings({"explorer_view": mode})
        except Exception as exc:
            telemetry.capture_exception(exc)
            logger.error("Could not persist explorer view: %s", exc)

    def _on_file_selected(self, file_info):
        if file_info is None:
            return
        self.selected_file = file_info
        if self.metadata_panel is not None:
            try:
                self.metadata_panel.show_file(file_info)
            except Exception as exc:
                telemetry.capture_exception(exc)
                logger.error("Metadata preview failed: %s", exc)
        self.show_status(f"Selected {file_info.name}")

    def _record_job(self, summary: dict):
        """Persist a finished batch summary so the History page can show it."""
        try:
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
        except Exception as exc:
            telemetry.capture_exception(exc)
            logger.error("Could not record job history: %s", exc)

    # --- Engine status and updates ---------------------------------------------

    def refresh_engine_status(self):
        """Show the selected engine's availability and version in the badge."""
        try:
            available = bool(self.engine.is_available())
            version = self.engine.get_version() if available else ""
        except Exception as exc:
            telemetry.capture_exception(exc)
            logger.error("Engine status check failed: %s", exc)
            self._style_engine_badge("Engine status unavailable", PALETTE["red"])
            return

        if available:
            self._style_engine_badge(
                f"{self.engine.label} connected \u00b7 v{version}",
                PALETTE["green"],
            )
        else:
            self._style_engine_badge(
                f"{self.engine.label} not found", PALETTE["red"])

    def check_for_updates(self):
        """Start an update check on a worker thread so the UI stays responsive."""
        try:
            self.update_button.configure(state="disabled", text="\u2026")
            self._style_engine_badge("Checking for updates\u2026", PALETTE["yellow"])
        except Exception:
            pass

        worker = threading.Thread(
            target=self._check_for_updates_worker,
            daemon=True,
        )
        worker.start()

        self._poll_update_queue()

    def _check_for_updates_worker(self):
        """Runs on the worker thread: does the network call, then hands off."""
        try:
            result = self.engine.check_for_update()
            if not isinstance(result, dict):
                result = {"up_to_date": None}
        except Exception as exc:
            telemetry.capture_exception(exc)
            logger.error("Update check failed: %s", exc)
            result = {"up_to_date": None}
        self.update_queue.put(result)

    def _poll_update_queue(self):
        """Runs on the UI thread: collects worker results and updates widgets."""
        try:
            if not self.winfo_exists():
                return
        except Exception:
            return

        try:
            result = self.update_queue.get_nowait()
        except queue.Empty:
            # Nothing ready yet; check again shortly (unless closing down).
            try:
                self.after(150, self._poll_update_queue)
            except Exception:
                pass
            return
        except Exception:
            return

        try:
            self.update_button.configure(state="normal", text="\u2191")
        except Exception:
            return

        # Remember the check outcome for the Dashboard engine card.
        if result.get("kind") != "update_result":
            self._last_update_info = result

        # In-app update outcome (put by _apply_update_worker).
        if result.get("kind") == "update_result":
            outcome = result.get("outcome", {})
            try:
                self.update_action_button.configure(state="normal", text="Update")
            except Exception:
                pass
            if outcome.get("ok"):
                self._hide_update_action()
                self._style_engine_badge(
                    f"{self.engine.label} connected \u00b7 "
                    f"v{self.engine.get_version()} \u2713",
                    PALETTE["green"],
                )
                self.show_status(outcome.get("message", "Update installed."))
            else:
                self._style_engine_badge(
                    f"Update failed: {outcome.get('message', 'unknown error')}",
                    PALETTE["red"],
                )
                self.show_status(outcome.get("message", "Update failed."),
                                 PALETTE["red"])
            return

        if result.get("up_to_date") is True:
            self._hide_update_action()
            self._style_engine_badge(
                f"{self.engine.label} connected \u00b7 "
                f"v{result.get('local_version', '')} \u2713",
                PALETTE["green"],
            )
        elif result.get("up_to_date") is False:
            self._show_update_action()
            self._style_engine_badge(
                f"Update available: {result.get('local_version')} \u2192 "
                f"{result.get('latest_version')}",
                PALETTE["yellow"],
            )
        else:
            self._hide_update_action()
            self._style_engine_badge("Update check failed", PALETTE["red"])

    # --- in-app engine update ---------------------------------------------------

    def _show_update_action(self):
        """Reveal the Update button (packed left of the check button)."""
        try:
            self.update_action_button.pack(
                side="right", padx=(0, 8), before=self.update_button)
        except Exception:
            pass

    def _hide_update_action(self):
        try:
            self.update_action_button.pack_forget()
        except Exception:
            pass

    def _apply_update(self):
        """Download and install the engine update on a worker thread."""
        try:
            self.update_action_button.configure(state="disabled", text="\u2026")
        except Exception:
            pass
        self._style_engine_badge(f"Updating {self.engine.label}\u2026",
                                 PALETTE["yellow"])
        worker = threading.Thread(
            target=self._apply_update_worker, daemon=True,
        )
        worker.start()
        self._poll_update_queue()

    def _apply_update_worker(self):
        try:
            outcome = self.engine.update_executable()
            if not isinstance(outcome, dict):
                outcome = {"ok": False, "message": "Unexpected update result."}
        except Exception as exc:
            telemetry.capture_exception(exc)
            logger.error("Engine update failed: %s", exc)
            outcome = {"ok": False, "message": str(exc)}
        self.update_queue.put({"kind": "update_result", "outcome": outcome})
