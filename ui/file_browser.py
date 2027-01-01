"""File Explorer page: folder selection, virtualized list/grid, selection.

Both views are virtualized (C2/C3): only the visible rows/tiles plus a
small overscan exist as widgets at any time, so folders with thousands of
files stay fast and window resize/maximize stays cheap. Items are placed
inside a canvas window; scrolling and resizing re-render only the visible
slice, and the selection highlight is re-applied from state so it survives
re-renders and mode switches.

Grid mode (C3) shows tiles with Pillow-generated thumbnails for images,
produced on one background worker thread and cached by (path, mtime).
Formats Pillow cannot read (e.g. HEIC) and videos fall back to the kind
icon. The active mode is reported through `on_view_change` so the main
window can persist it.

Reports selections through callbacks so the main window stays in charge of
what happens next (status bar, metadata preview).
"""

import math
import queue
import threading
import tkinter as tk
from pathlib import Path

import customtkinter as ctk
from tkinter import filedialog

from config import EXPLORER_VIEWS, MEDIA_ICONS, PALETTE
from core.metadata import compare_timestamps, get_timestamp_fields
from core.scanner import scan_directory
from ui.theme import (
    RADIUS_LG,
    RADIUS_MD,
    RADIUS_SM,
    button,
    card,
    font,
    icon_disc,
    mix,
    overline,
    switch,
)
from utils import logger, telemetry
from utils.icons import load_icon

ROW_ICON_SIZE = 18
FOLDER_ICON_SIZE = 18

# Virtual-list geometry. Rows are fixed-height and placed on a canvas.
ROW_HEIGHT = 42
ROW_OVERSCAN = 6

# Grid (tile) view geometry.
TILE_WIDTH = 160
TILE_HEIGHT = 180
TILE_GAP = 12
TILE_OVERSCAN_ROWS = 4
THUMB_SIZE = (132, 88)
THUMB_CACHE_LIMIT = 200

# Background date check (mobile parity): ExifTool/Python engines read files
# in batches off the UI thread so "Select mismatches" and per-row status
# chips work without blocking folder scans.
MISMATCH_CHUNK = 25
MISMATCH_POLL_MS = 100


def _selected_bg() -> str:
    """Amber-tinted row highlight derived from the live palette."""
    return mix(PALETTE["primary"], PALETTE["surface_low"], 0.16)


def _preview_bg() -> str:
    """Subtle lift on the single file currently shown in Metadata Preview."""
    return mix(PALETTE["surface_high"], PALETTE["surface_low"], 0.58)


def _hover_bg() -> str:
    return PALETTE["surface_high"]


def _path_key(path) -> str:
    """Stable selection key for a path (never raises)."""
    try:
        return str(path)
    except Exception:
        return ""


def _info_key(info) -> str:
    try:
        return _path_key(info.path)
    except Exception:
        return ""

# Extensions Pillow can decode into thumbnails; anything else (HEIC, ...)
# falls back to the kind icon instead of raising.
THUMBNAILABLE_EXTENSIONS = {
    ".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff", ".webp", ".gif",
}

# Toggle button labels: each shows the mode it switches TO.
_TOGGLE_LABELS = {"list": "\u25a6 Grid", "grid": "\u2630 List"}


def format_size(size_bytes: int) -> str:
    """Human-readable file size, e.g. '1.4 GB'."""
    size = float(size_bytes)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size < 1024 or unit == "TB":
            if unit == "B":
                return f"{int(size)} {unit}"
            return f"{size:.1f} {unit}"
        size /= 1024


def _format_date(file_modify_date) -> str:
    """'YYYY-MM-DD HH:MM' for the list column; never raises."""
    try:
        return file_modify_date.strftime("%Y-%m-%d %H:%M")
    except (AttributeError, ValueError):
        return ""


def _format_date_short(file_modify_date) -> str:
    """'YYYY-MM-DD' for the tile meta line; never raises."""
    try:
        return file_modify_date.strftime("%Y-%m-%d")
    except (AttributeError, ValueError):
        return ""


def _truncate(name: str, limit: int = 18) -> str:
    """Shorten a file name for the tile caption, keeping the extension."""
    if len(name) <= limit:
        return name
    if "." in name:
        stem, dot = name.rsplit(".", 1)
        keep = limit - len(dot) - 2  # ellipsis + dot
        if keep < 4:
            keep = max(4, limit - len(dot) - 1)
        return f"{stem[:keep].rstrip()}\u2026.{dot}"
    return f"{name[:limit - 1].rstrip()}\u2026"


class FileBrowser(ctk.CTkFrame):
    """Folder card, recursive-scan toggle, and a virtualized file list."""

    def __init__(self, master, on_file_selected=None, on_files_changed=None,
                 on_view_change=None, recursive_default: bool = False,
                 view: str = "list", on_selection_changed=None, engine=None):
        super().__init__(master, fg_color="transparent")
        self.on_file_selected = on_file_selected
        self.on_files_changed = on_files_changed
        self.on_view_change = on_view_change
        self.on_selection_changed = on_selection_changed
        # Metadata engine used for the background mismatch/date check.
        self.engine = engine
        self.recursive_default = recursive_default
        self.view_mode = view if view in EXPLORER_VIEWS else "list"

        self.current_folder: "Path | None" = None
        self.selected_file = None
        # Last scan's FileInfo objects; the Monitor page batches over this list.
        self.files: list = []
        # Mobile-style multi-selection: checked path keys (set of str).
        self.selected_paths: set[str] = set()
        self._mismatch: dict[str, "bool | None"] = {}
        self._mismatch_pending = False
        self._pending_select_mismatches = False

        # Background-scan state: load_folder runs the scan on a worker and
        # polls the result here. `_scan_generation` marks which scan is
        # current so rapid Browse/toggle clicks drop stale results.
        self._scan_generation = 0
        self._scan_results: "queue.Queue" = queue.Queue()
        self._scan_poll_id = None

        # Background mismatch check state.
        self._mismatch_generation = 0
        self._mismatch_stop: "threading.Event | None" = None
        self._mismatch_results: "queue.Queue" = queue.Queue()
        self._mismatch_total = 0
        self._mismatch_done = 0
        self._mismatch_polling = False
        self._mismatch_poll_id = None

        # Virtualization state: index -> widget for the visible slice.
        self._visible_rows: dict[int, ctk.CTkFrame] = {}
        self._grid_tiles: dict[int, ctk.CTkFrame] = {}
        self._tile_img_labels: dict[int, ctk.CTkLabel] = {}
        self._row_checks: dict[int, ctk.CTkCheckBox] = {}
        self._tile_checks: dict[int, ctk.CTkCheckBox] = {}
        self._row_chips: dict[int, ctk.CTkLabel] = {}
        self._tile_chips: dict[int, ctk.CTkLabel] = {}
        self._render_range = (0, 0)
        self._grid_range = (0, 0)
        self._grid_cols = 1
        self._resize_after_id = None
        self._scroll_region_cache = None
        self._window_size_cache = (0, 0)
        self._scrollbar_cache = None
        self._empty_label = None

        # Thumbnail pipeline (C3). One worker thread consumes requests;
        # results arrive on the UI thread via queue polling. The cache is
        # keyed by (path, mtime) so edited files get fresh thumbnails.
        self._thumb_cache: dict = {}
        self._thumb_pending: set = set()
        self._thumb_requests: "queue.Queue" = queue.Queue()
        self._thumb_results: "queue.Queue" = queue.Queue()
        self._thumb_worker: "threading.Thread | None" = None
        self._thumb_polling = False
        self._thumb_poll_id = None

        self._build_folder_card()
        self._build_list_card()
        self._apply_view_mode_widgets()
        self._update_selection_ui()
        self._update_mismatch_ui()

    # --- construction -------------------------------------------------------

    def _build_folder_card(self):
        folder_card = card(self, corner_radius=RADIUS_LG)
        folder_card.pack(fill="x", pady=(0, 14))

        row = ctk.CTkFrame(folder_card, fg_color="transparent")
        row.pack(fill="x", padx=16, pady=(14, 6))

        self.folder_icon = icon_disc(
            row, "explorer", PALETTE["primary"], size=38,
            bg_key="primary_container", icon_size=20,
            fallback=MEDIA_ICONS.get("other", ""),
        )
        self.folder_icon.pack(side="left", padx=(0, 12))

        folder_text = ctk.CTkFrame(row, fg_color="transparent")
        folder_text.pack(side="left", fill="x", expand=True)
        overline(folder_text, "Source folder").pack(anchor="w")

        self.folder_label = ctk.CTkLabel(
            folder_text,
            text="No folder selected",
            text_color=PALETTE["text"],
            anchor="w",
            font=font(12, "bold"),
        )
        self.folder_label.pack(anchor="w")

        browse_button = button(
            row,
            text="Browse",
            kind="primary",
            width=96,
            height=38,
            command=self._browse,
        )
        browse_button.pack(side="right")

        self.recursive_var = ctk.BooleanVar(value=self.recursive_default)
        self.recursive_check = switch(
            folder_card,
            text="Include subfolders",
            variable=self.recursive_var,
            command=self._on_recursive_toggled,
        )
        self.recursive_check.pack(anchor="w", padx=16, pady=(0, 14))

    def _build_list_card(self):
        self.list_card = card(self, corner_radius=RADIUS_LG)
        self.list_card.pack(fill="both", expand=True)

        header = ctk.CTkFrame(self.list_card, fg_color="transparent")
        header.pack(fill="x", padx=18, pady=(14, 8))

        header_font = font(9, "bold")

        self.file_name_header = ctk.CTkLabel(
            header, text="FILE NAME", text_color=PALETTE["primary"],
            font=header_font,
        )

        # Column headers mirror the row layout (status chip, modified, size)
        # so labels sit above their values; the view toggle sits left of
        # them. _apply_view_mode_widgets packs them consistently for list
        # and grid modes.
        self.size_header = ctk.CTkLabel(
            header, text="SIZE", text_color=PALETTE["text_muted"],
            font=header_font, width=64,
        )
        self.modified_header = ctk.CTkLabel(
            header, text="MODIFIED", text_color=PALETTE["text_muted"],
            font=header_font, width=120,
        )
        self.status_header = ctk.CTkLabel(
            header, text="DATE", text_color=PALETTE["text_muted"],
            font=header_font, width=76,
        )

        self.view_toggle = ctk.CTkButton(
            header,
            text=_TOGGLE_LABELS[self.view_mode],
            width=84,
            height=30,
            corner_radius=15,
            fg_color=PALETTE["surface_high"],
            hover_color=PALETTE["surface_highest"],
            text_color=PALETTE["text"],
            font=font(10, "bold"),
            command=self._toggle_view,
        )

        # Mobile-style selection shortcuts: count, mismatch progress and
        # Select all / Select mismatches / Clear.
        select_bar = ctk.CTkFrame(self.list_card, fg_color="transparent")
        select_bar.pack(fill="x", padx=18, pady=(0, 8))

        self.selection_label = ctk.CTkLabel(
            select_bar, text="0 selected", text_color=PALETTE["text"],
            font=font(11, "bold"),
        )
        self.selection_label.pack(side="left")

        self.mismatch_status_label = ctk.CTkLabel(
            select_bar, text="", text_color=PALETTE["text_muted"],
            font=font(10),
        )
        self.mismatch_status_label.pack(side="left", padx=(10, 0))

        self.clear_button = button(
            select_bar, text="Clear", kind="ghost", width=54, height=28,
            font=font(10, "bold"), command=self.clear_selection,
        )
        self.clear_button.pack(side="right", padx=(4, 0))

        self.select_mismatches_button = button(
            select_bar, text="Select mismatches", kind="ghost", width=124,
            height=28, font=font(10, "bold"),
            text_color=PALETTE["primary"],
            command=self.select_mismatches,
        )
        self.select_mismatches_button.pack(side="right", padx=(4, 0))

        self.select_all_button = button(
            select_bar, text="Select all", kind="ghost", width=80,
            height=28, font=font(10, "bold"),
            text_color=PALETTE["primary"],
            command=self.select_all,
        )
        self.select_all_button.pack(side="right", padx=(4, 0))

        container = ctk.CTkFrame(self.list_card, fg_color="transparent")
        container.pack(fill="both", expand=True, padx=(10, 6), pady=(0, 10))
        # The empty-state card is overlaid on this container (not inside the
        # virtualized list window, which shrinks to 1px when there are no rows).
        self._list_container = container

        self.list_canvas = tk.Canvas(
            container, highlightthickness=0, bd=0,
            bg=PALETTE["surface_low"],
        )
        self.list_scroll = ctk.CTkScrollbar(
            container, command=self.list_canvas.yview,
            fg_color="transparent",
            button_color=PALETTE["outline"],
            button_hover_color=PALETTE["primary"],
        )
        self.list_canvas.configure(yscrollcommand=self._on_scroll_set)

        self.list_scroll.pack(side="right", fill="y")
        self.list_canvas.pack(side="left", fill="both", expand=True)

        # Rows and tiles live inside this window frame, placed at fixed
        # offsets.
        self.list_window = ctk.CTkFrame(self.list_canvas, fg_color="transparent")
        self._window_id = self.list_canvas.create_window(
            (0, 0), window=self.list_window, anchor="nw",
        )

        # Children (rows/tiles) swallow wheel events; bind the frame too so
        # the wheel works over gaps and empty areas inside the window.
        self.list_window.bind("<MouseWheel>", self._on_wheel)
        self.list_window.bind("<Button-4>", self._on_wheel)
        self.list_window.bind("<Button-5>", self._on_wheel)
        self.list_canvas.bind("<Configure>", self._on_canvas_configure)
        self.list_canvas.bind("<MouseWheel>", self._on_wheel)
        self.list_canvas.bind("<Button-4>", self._on_wheel)   # Linux up
        self.list_canvas.bind("<Button-5>", self._on_wheel)   # Linux down

        self._show_empty("Select a folder to browse its media files.")

    # --- behavior -----------------------------------------------------------

    def _browse(self):
        folder = filedialog.askdirectory(title="Select media folder")
        if folder:
            self.load_folder(folder)

    def _on_recursive_toggled(self):
        if self.current_folder is not None:
            self.load_folder(self.current_folder)

    def load_folder(self, path):
        """Start a background scan of `path`; the UI thread never blocks.

        Large folders (thousands of entries, recursive) used to freeze the
        window while scan_directory ran inline. The scan now runs on a
        worker thread and results arrive through a queue drained by
        `_poll_scan`. A generation counter drops results from scans a
        later load_folder has superseded.
        """
        self.current_folder = Path(path)
        self.selected_file = None
        self._cancel_mismatch()
        self._mismatch.clear()
        self._mismatch_pending = False
        self._pending_select_mismatches = False
        self._mismatch_total = 0
        self._mismatch_done = 0
        self.selected_paths.clear()
        self.files = []
        self._destroy_all_items()
        self._update_selection_ui()
        self._update_mismatch_ui()
        self._notify_selection_changed()
        self._scan_generation += 1

        self.folder_label.configure(
            text=f"Scanning {self.current_folder} \u2026",
            text_color=PALETTE["text"],
        )
        if self.on_files_changed is not None:
            self.on_files_changed(0)

        try:
            worker = threading.Thread(
                target=self._scan_worker,
                args=(self.current_folder, self.recursive_var.get(),
                      self._scan_generation),
                daemon=True,
            )
            worker.start()
        except Exception as exc:
            telemetry.capture_exception(exc)
            logger.error("Could not start folder scan: %s", exc)
            self.folder_label.configure(
                text=str(self.current_folder), text_color=PALETTE["text"])
            self._show_empty("Could not scan this folder.")
            return
        self._poll_scan()

    def _scan_worker(self, folder, recursive, generation):
        """Runs off the UI thread: scan, then hand the result over.

        A failure in the scanner must never leave the UI stuck on
        "Scanning...": it is reported and an empty result is delivered so
        the page settles on its empty state.
        """
        try:
            files = scan_directory(folder, recursive=recursive)
        except Exception as exc:
            telemetry.capture_exception(exc)
            logger.error("Folder scan failed for %s: %s", folder, exc)
            files = []
        self._scan_results.put((generation, files))

    def _poll_scan(self):
        """Runs on the UI thread: apply the freshest scan result."""
        self._scan_poll_id = None
        try:
            generation, files = self._scan_results.get_nowait()
        except queue.Empty:
            try:
                if self.winfo_exists():
                    self._scan_poll_id = self.after(60, self._poll_scan)
            except Exception:
                self._scan_poll_id = None
            return

        try:
            if not self.winfo_exists():
                return
        except Exception:
            return

        if generation != self._scan_generation:
            # Superseded by a newer load_folder; keep polling for that one.
            self._poll_scan()
            return

        try:
            self._apply_scan(files)
        except Exception as exc:
            telemetry.capture_exception(exc)
            logger.error("Could not display scan results: %s", exc)

    def _apply_scan(self, files):
        """Populate the virtualized list or grid from a finished scan."""
        self.files = list(files or [])
        # Mobile parity: every freshly scanned file starts checked so the
        # default batch still covers the whole folder; narrowing the batch
        # is then a matter of unchecking or using Select mismatches.
        self.selected_paths = {_info_key(info) for info in self.files}
        self._pending_select_mismatches = False

        self.folder_label.configure(
            text=str(self.current_folder),
            text_color=PALETTE["text"],
        )

        if self.files:
            self._hide_empty()
        else:
            self._show_empty("No media files found in this folder.")

        self._update_scroll_region()
        self._start_mismatch_check()
        self._refresh_view()
        if self.view_mode == "grid":
            self._start_thumb_polling()
        self._update_selection_ui()

        if self.on_files_changed is not None:
            self.on_files_changed(len(self.files))
        self._notify_selection_changed()

    # --- view mode ------------------------------------------------------------

    def _toggle_view(self):
        target = "grid" if self.view_mode == "list" else "list"
        self._set_mode(target)

    def _set_mode(self, mode: str):
        """Switch between list and grid, keeping selection state."""
        if mode not in EXPLORER_VIEWS or mode == self.view_mode:
            return
        self.view_mode = mode
        self._destroy_all_items()
        self._apply_view_mode_widgets()
        self._update_scroll_region()
        self._refresh_view()
        if mode == "grid":
            self._start_thumb_polling()
        if self.on_view_change is not None:
            self.on_view_change(mode)

    def _apply_view_mode_widgets(self):
        """Show/hide column headers and relabel the toggle for the mode."""
        self.view_toggle.configure(text=_TOGGLE_LABELS[self.view_mode])
        headers = (self.file_name_header, self.size_header,
                   self.modified_header, self.status_header)
        for widget in headers:
            widget.pack_forget()
        self.view_toggle.pack_forget()
        if self.view_mode == "grid":
            self.view_toggle.pack(side="right", padx=(8, 0))
            return
        self.file_name_header.pack(side="left")
        # Packed rightmost-first so visually the columns run
        # [toggle] [DATE] [MODIFIED] [SIZE], matching each row.
        self.size_header.pack(side="right", padx=(6, 16))
        self.modified_header.pack(side="right", padx=(6, 12))
        self.status_header.pack(side="right", padx=(4, 6))
        self.view_toggle.pack(side="right", padx=(8, 0))

    # --- item lifecycle --------------------------------------------------------

    def _destroy_all_items(self):
        for row in self._visible_rows.values():
            row.destroy()
        self._visible_rows.clear()
        for tile in self._grid_tiles.values():
            tile.destroy()
        self._grid_tiles.clear()
        self._tile_img_labels.clear()
        self._row_checks.clear()
        self._tile_checks.clear()
        self._row_chips.clear()
        self._tile_chips.clear()
        self._render_range = (0, 0)
        self._grid_range = (0, 0)

    # --- virtualization ------------------------------------------------------

    def _scaling(self) -> float:
        """Current CustomTkinter widget scaling (DPI) factor.

        CTk scales widget sizes and `.place()` x/y offsets, but the raw
        tk.Canvas scrollregion and virtualization math are in physical
        pixels. Mixing the two made rows land at 1.x their logical offset
        on high-DPI displays, leaving blank space when scrolling.
        """
        tracker = getattr(ctk, "ScalingTracker", None)
        if tracker is None:
            return 1.0
        try:
            scaling = float(tracker.get_widget_scaling(self))
        except Exception:
            return 1.0
        return scaling if scaling > 0 else 1.0

    def _grid_columns(self) -> int:
        logical_width = self.list_canvas.winfo_width() / self._scaling()
        return max(1, (max(1, int(logical_width)) + TILE_GAP)
                   // (TILE_WIDTH + TILE_GAP))

    def _update_scroll_region(self):
        scaling = self._scaling()
        width = max(1, self.list_canvas.winfo_width())
        if self.view_mode == "grid" and self.files:
            cols = self._grid_columns()
            rows = math.ceil(len(self.files) / cols)
            height = rows * (TILE_HEIGHT + TILE_GAP) * scaling
        else:
            height = len(self.files) * ROW_HEIGHT * scaling
        height = max(1, int(math.ceil(height)))
        size = (width, height)
        try:
            if size != self._scroll_region_cache:
                self._scroll_region_cache = size
                self.list_canvas.configure(
                    scrollregion=(0, 0, width, height),
                    # Unit = 1px so yview_scroll clamps exactly at the bottom;
                    # larger increments let Tk overshoot the last row.
                    yscrollincrement=1,
                )
            # The canvas window frame clips its children: a frame left at
            # its natural size (200px) hides every row/tile placed below it.
            # Force the item to the full content size so nothing clips. Only
            # send the dimension(s) that actually changed so Tk doesn't
            # resize the whole visible child tree needlessly.
            old_width, old_height = self._window_size_cache
            changes = {}
            if width != old_width:
                changes["width"] = width
            if height != old_height:
                changes["height"] = height
            if changes:
                self._window_size_cache = size
                self.list_canvas.itemconfigure(self._window_id, **changes)
        except tk.TclError:
            pass

    def _on_window_configure(self, _event):
        # Kept for callers/tests; window configure is coalesced with resize.
        self._schedule_view_refresh()

    def _on_canvas_configure(self, event):
        # Do NO layout work here: live drags fire Configure dozens of times
        # per second, and resizing the canvas window / rebuilding rows each
        # time is what made resizing feel laggy. Coalesce until the drag
        # settles, then update once in _apply_resize.
        self._schedule_view_refresh()

    def _schedule_view_refresh(self, delay: int = 220):
        if self._resize_after_id is not None:
            try:
                self.after_cancel(self._resize_after_id)
            except Exception:
                pass
        try:
            self._resize_after_id = self.after(delay, self._apply_resize)
        except tk.TclError:
            self._resize_after_id = None

    def _apply_resize(self):
        self._resize_after_id = None
        try:
            if not self.winfo_exists():
                return
        except Exception:
            return
        try:
            self._update_scroll_region()
            self._refresh_view()
        except tk.TclError:
            pass

    def _on_scroll_set(self, first, last):
        # During an active resize, wait for _apply_resize rather than
        # redrawing the CTk scrollbar on every Configure event.
        if self._resize_after_id is not None:
            return
        values = (first, last)
        if self._scrollbar_cache != values:
            self._scrollbar_cache = values
            try:
                self.list_scroll.set(first, last)
            except Exception:
                pass
        self._refresh_view()

    def _on_wheel(self, event):
        if getattr(event, "num", 0) == 4:
            direction = -1
            steps = 1
        elif getattr(event, "num", 0) == 5:
            direction = 1
            steps = 1
        else:
            direction = -1 if event.delta > 0 else 1
            steps = max(1, abs(int(event.delta)) // 120)
        scaling = self._scaling()
        if self.view_mode == "grid":
            step = (TILE_HEIGHT + TILE_GAP) * scaling
        else:
            step = ROW_HEIGHT * scaling
        # yscrollincrement is 1px, so "units" are pixels.
        try:
            self.list_canvas.yview_scroll(
                direction * steps * max(1, int(round(step))), "units",
            )
        except tk.TclError:
            pass

    def _refresh_view(self):
        """Create/destroy widgets for the visible slice of the active mode."""
        try:
            if self.view_mode == "grid":
                self._refresh_grid()
            else:
                self._refresh_list()
        except tk.TclError:
            # Widget tree is being torn down (theme rebuild / window close).
            pass

    def _refresh_list(self):
        canvas_height = self.list_canvas.winfo_height()
        if canvas_height <= 2:
            # Not laid out yet (startup/rebuild); retry once mapped.
            if self.files:
                try:
                    self.after(60, self._refresh_view)
                except tk.TclError:
                    pass
            return

        total = len(self.files)
        if total == 0:
            return

        stride = ROW_HEIGHT * self._scaling()
        ytop = self.list_canvas.canvasy(0)
        ybot = self.list_canvas.canvasy(canvas_height)

        start = max(0, int(ytop // stride) - ROW_OVERSCAN)
        end = min(total, int(ybot // stride) + 1 + ROW_OVERSCAN)

        if (start, end) == self._render_range:
            return

        # Keep a spare overscan band around the visible slice so small
        # scroll/height jitters (e.g. dragging a window edge) reuse existing
        # rows instead of destroying and rebuilding them on every step.
        keep_start = max(0, start - ROW_OVERSCAN)
        keep_end = min(total, end + ROW_OVERSCAN)
        for index in [i for i in self._visible_rows
                      if i < keep_start or i >= keep_end]:
            self._visible_rows.pop(index).destroy()
            self._row_checks.pop(index, None)
            self._row_chips.pop(index, None)

        for index in range(start, end):
            if index not in self._visible_rows:
                self._visible_rows[index] = self._create_row(index)

        self._render_range = (start, end)

    def _drop_tile(self, index: int):
        tile = self._grid_tiles.pop(index, None)
        self._tile_img_labels.pop(index, None)
        self._tile_checks.pop(index, None)
        self._tile_chips.pop(index, None)
        if tile is not None:
            try:
                tile.destroy()
            except tk.TclError:
                pass

    def _place_tile(self, tile, index: int, cols: int):
        row_index, col = divmod(index, cols)
        tile.place_configure(
            x=col * (TILE_WIDTH + TILE_GAP),
            y=row_index * (TILE_HEIGHT + TILE_GAP),
        )

    def _refresh_grid(self):
        canvas_height = self.list_canvas.winfo_height()
        if canvas_height <= 2:
            if self.files:
                try:
                    self.after(60, self._refresh_view)
                except tk.TclError:
                    pass
            return

        total = len(self.files)
        if total == 0:
            return

        cols = self._grid_columns()
        cols_changed = cols != self._grid_cols
        if cols_changed:
            # Reflow for a new column count without throwing the visible
            # tiles away: keep their widgets/thumbnails/checkboxes and just
            # reposition them after the range is checked below. Rebuilding
            # every tile on each column-count change made grid resizing
            # noticeably slower than list resizing.
            self._grid_cols = cols
        stride = (TILE_HEIGHT + TILE_GAP) * self._scaling()
        total_rows = math.ceil(total / cols)

        ytop = self.list_canvas.canvasy(0)
        ybot = self.list_canvas.canvasy(canvas_height)

        first_row = max(0, int(ytop // stride) - TILE_OVERSCAN_ROWS)
        last_row = min(total_rows, int(ybot // stride) + 1 + TILE_OVERSCAN_ROWS)

        start = first_row * cols
        end = min(total, last_row * cols)

        if not cols_changed and (start, end) == self._grid_range:
            return

        # Keep existing tiles (including a margin around the visible range) so
        # dragging a window edge back and forth reuses widgets/thumbnails/
        # checkbox state instead of rebuilding. Far-away tiles are dropped so
        # the pool stays bounded.
        if cols_changed:
            span = max(end - start, cols)
            keep_start = max(0, start - 2 * span)
            keep_end = min(total, end + 2 * span)
        else:
            margin = TILE_OVERSCAN_ROWS * cols
            keep_start = max(0, start - margin)
            keep_end = min(total, end + margin)
        for index in [i for i in self._grid_tiles
                      if i < keep_start or i >= keep_end]:
            self._drop_tile(index)

        if cols_changed:
            # Reposition every retained tile for the new column count.
            for index, tile in list(self._grid_tiles.items()):
                try:
                    self._place_tile(tile, index, cols)
                except tk.TclError:
                    pass

        for index in range(start, end):
            if index not in self._grid_tiles:
                self._grid_tiles[index] = self._create_tile(index, cols)

        self._grid_range = (start, end)

    def _chip_state(self, key: str) -> tuple[str, str]:
        """(label, color) for a row/tile's date status chip."""
        if key in self._mismatch:
            flag = self._mismatch[key]
            if flag is True:
                return "mismatch", PALETTE["yellow"]
            if flag is False:
                return "match", PALETTE["green"]
            return "no date", PALETTE["text_muted"]
        if self._mismatch_pending:
            return "\u2026", PALETTE["text_muted"]
        return "no date", PALETTE["text_muted"]

    def _make_status_chip(self, parent, key: str) -> ctk.CTkLabel:
        text, color = self._chip_state(key)
        return ctk.CTkLabel(
            parent, text=text, text_color=color,
            fg_color=mix(color, PALETTE["surface_low"], 0.14),
            corner_radius=10, height=22, width=76,
            font=font(9, "bold"),
        )

    def _make_checkbox(self, parent, checked: bool, index: int,
                       bg_color: str = "transparent"):
        check = ctk.CTkCheckBox(
            parent, text="", width=24, height=24,
            checkbox_width=20, checkbox_height=20,
            corner_radius=6, border_width=2,
            fg_color=PALETTE["primary"],
            hover_color=PALETTE["primary_hover"],
            border_color=PALETTE["outline"],
            checkmark_color=PALETTE["on_primary"],
            bg_color=bg_color,
            command=lambda i=index: self._toggle_selected_index(i),
        )
        if checked:
            check.select()
        check.bind("<MouseWheel>", self._on_wheel)
        check.bind("<Button-4>", self._on_wheel)
        check.bind("<Button-5>", self._on_wheel)
        return check

    def _create_row(self, index: int) -> ctk.CTkFrame:
        info = self.files[index]
        key = _info_key(info)
        selected = key in self.selected_paths
        preview = (
            self.selected_file is not None
            and _path_key(self.selected_file.path) == key
        )
        if selected:
            row_bg = _selected_bg()
        elif preview:
            row_bg = _preview_bg()
        else:
            row_bg = "transparent"
        # CTk widgets take width/height in the constructor, not in place().
        # Disable pack propagation so the frame keeps its configured height
        # instead of shrinking to the labels' requested size; relwidth fills
        # the canvas window regardless of DPI scaling.
        row = ctk.CTkFrame(
            self.list_window,
            fg_color=row_bg,
            corner_radius=14,
            width=1,
            height=ROW_HEIGHT,
        )
        row.pack_propagate(False)
        row.place(x=0, y=index * ROW_HEIGHT, relwidth=1.0)

        check = self._make_checkbox(row, selected, index)
        check.pack(side="left", padx=(10, 4))
        self._row_checks[index] = check

        kind_color = {
            "image": PALETTE["primary"],
            "video": PALETTE["secondary"],
        }.get(info.kind, PALETTE["text_muted"])
        icon_widget = icon_disc(
            row,
            info.kind if info.kind in ("image", "video") else "file",
            kind_color,
            size=28,
            bg_key="surface_high",
            icon_size=16,
            fallback=MEDIA_ICONS.get(info.kind, MEDIA_ICONS["other"]),
        )
        icon_widget.pack(side="left", padx=(0, 8))

        name = ctk.CTkLabel(
            row, text=info.name, anchor="w", text_color=PALETTE["text"],
            font=font(12, "bold"),
        )
        name.pack(side="left", fill="x", expand=True)

        size = ctk.CTkLabel(
            row, text=format_size(info.size_bytes), width=64,
            text_color=PALETTE["text_muted"], font=font(11),
        )
        size.pack(side="right", padx=(6, 16))

        modified = ctk.CTkLabel(
            row, text=_format_date(info.file_modify_date), width=120,
            text_color=PALETTE["text_muted"], font=font(11),
        )
        modified.pack(side="right", padx=(6, 12))

        chip = self._make_status_chip(row, key)
        chip.pack(side="right", padx=(4, 6))
        self._row_chips[index] = chip

        # Children swallow clicks and wheel events, so bind every widget.
        for widget in (row, icon_widget, name, size, modified, chip):
            widget.bind("<Button-1>", lambda _event, i=index: self._select_index(i))
            widget.bind("<MouseWheel>", self._on_wheel)
            widget.bind("<Button-4>", self._on_wheel)
            widget.bind("<Button-5>", self._on_wheel)

        return row

    def _create_tile(self, index: int, cols: int) -> ctk.CTkFrame:
        info = self.files[index]
        key = _info_key(info)
        row_index, col = divmod(index, cols)
        selected = key in self.selected_paths
        preview = (
            self.selected_file is not None
            and _path_key(self.selected_file.path) == key
        )
        if selected:
            tile_border = PALETTE["primary"]
        elif preview:
            tile_border = PALETTE["outline"]
        else:
            tile_border = PALETTE["outline_variant"]
        tile = ctk.CTkFrame(
            self.list_window,
            fg_color=_selected_bg() if selected else PALETTE["surface_high"],
            corner_radius=RADIUS_MD,
            border_width=1,
            border_color=tile_border,
            width=TILE_WIDTH,
            height=TILE_HEIGHT,
        )
        tile.pack_propagate(False)
        tile.place(
            x=col * (TILE_WIDTH + TILE_GAP),
            y=row_index * (TILE_HEIGHT + TILE_GAP),
        )

        # Thumbnail area: kind icon for now, replaced when a thumbnail
        # arrives from the worker (images only).
        thumb_label = ctk.CTkLabel(
            tile, text="", width=THUMB_SIZE[0], height=THUMB_SIZE[1],
            fg_color=PALETTE["surface_lowest"],
            corner_radius=RADIUS_SM,
            text_color=PALETTE["text_muted"], font=font(26),
        )
        icon = load_icon(
            info.kind if info.kind in ("image", "video") else "file",
            PALETTE["text_muted"], 44,
        )
        if icon is not None:
            thumb_label.configure(image=icon)
        else:
            thumb_label.configure(
                text=MEDIA_ICONS.get(info.kind, MEDIA_ICONS["other"])
            )
        thumb_label.pack(pady=(10, 6))
        self._tile_img_labels[index] = thumb_label

        name = ctk.CTkLabel(
            tile, text=_truncate(info.name),
            text_color=PALETTE["text"], font=font(10, "bold"),
        )
        name.pack(padx=8)

        meta = ctk.CTkLabel(
            tile,
            text=f"{format_size(info.size_bytes)} \u00b7 "
                 f"{_format_date_short(info.file_modify_date)}",
            text_color=PALETTE["text_muted"], font=font(9),
        )
        meta.pack(pady=(2, 10))

        # Checkbox + date chip overlay the thumbnail corners, matching the
        # mobile grid's selectable tiles.
        check = self._make_checkbox(
            tile, selected, index, bg_color=PALETTE["surface_lowest"],
        )
        check.place(x=10, y=10)
        check.lift()
        self._tile_checks[index] = check

        chip = self._make_status_chip(tile, key)
        chip.place(relx=1.0, x=-10, y=10, anchor="ne")
        chip.lift()
        self._tile_chips[index] = chip

        self._request_thumbnail(index)

        for widget in (tile, thumb_label, name, meta, chip):
            widget.bind("<Button-1>", lambda _event, i=index: self._select_index(i))
            widget.bind("<MouseWheel>", self._on_wheel)
            widget.bind("<Button-4>", self._on_wheel)
            widget.bind("<Button-5>", self._on_wheel)

        return tile

    # --- selection -----------------------------------------------------------

    @property
    def selected_count(self) -> int:
        return len(self.selected_paths)

    @property
    def selected_files(self) -> list:
        """FileInfo objects currently checked, in list order."""
        if not self.selected_paths:
            return []
        return [info for info in self.files
                if _info_key(info) in self.selected_paths]

    def _select_index(self, index: int):
        """Highlight the clicked row/tile for preview and notify the window."""
        if not (0 <= index < len(self.files)):
            return
        self.selected_file = self.files[index]
        self._rehighlight()
        if self.on_file_selected is not None:
            self.on_file_selected(self.selected_file)

    def _toggle_selected_index(self, index: int):
        if not (0 <= index < len(self.files)):
            return
        key = _info_key(self.files[index])
        if key in self.selected_paths:
            self.selected_paths.discard(key)
        else:
            self.selected_paths.add(key)
        self._pending_select_mismatches = False
        self._rehighlight()
        self._update_selection_ui()
        self._notify_selection_changed()

    def select_all(self):
        self.selected_paths = {_info_key(info) for info in self.files}
        self._pending_select_mismatches = False
        self._rehighlight()
        self._update_selection_ui()
        self._notify_selection_changed()

    def select_mismatches(self):
        self.selected_paths = {
            _info_key(info) for info in self.files
            if self._mismatch.get(_info_key(info)) is True
        }
        # If the background check is still running, re-apply once it ends
        # so a click made mid-check still lands on every mismatched file.
        self._pending_select_mismatches = bool(self._mismatch_pending)
        self._rehighlight()
        self._update_selection_ui()
        self._notify_selection_changed()

    def clear_selection(self):
        self.selected_paths.clear()
        self._pending_select_mismatches = False
        self._rehighlight()
        self._update_selection_ui()
        self._notify_selection_changed()

    def _notify_selection_changed(self):
        if self.on_selection_changed is None:
            return
        try:
            self.on_selection_changed(self.selected_files)
        except Exception as exc:
            telemetry.capture_exception(exc)
            logger.error("Selection callback failed: %s", exc)

    def _update_selection_ui(self):
        try:
            total = len(self.files)
            count = len(self.selected_paths)
            text = (f"{count} of {total} selected" if total
                    else "0 selected")
            self.selection_label.configure(text=text)
            state = "normal" if total > 0 else "disabled"
            for widget in (self.select_all_button,
                           self.select_mismatches_button,
                           self.clear_button):
                widget.configure(state=state)
        except Exception:
            pass

    def _update_mismatch_ui(self):
        try:
            if not self.files:
                text, color = "", PALETTE["text_muted"]
            elif self._mismatch_pending:
                found = sum(1 for value in self._mismatch.values()
                            if value is True)
                text = (f"Checking dates \u2026 {self._mismatch_done}/"
                        f"{self._mismatch_total}")
                if found:
                    text += (f" \u00b7 {found} mismatch"
                             f"{'es' if found != 1 else ''}")
                color = PALETTE["yellow"] if found else PALETTE["text_muted"]
            else:
                mismatches = sum(1 for value in self._mismatch.values()
                                 if value is True)
                text = (f"{mismatches} mismatch"
                        f"{'es' if mismatches != 1 else ''}")
                color = (PALETTE["yellow"] if mismatches
                         else PALETTE["text_muted"])
            self.mismatch_status_label.configure(text=text, text_color=color)
        except Exception:
            pass

    def _update_visible_chips(self):
        grid = self.view_mode == "grid"
        chips = self._tile_chips if grid else self._row_chips
        for index, chip in list(chips.items()):
            if not (0 <= index < len(self.files)):
                continue
            text, color = self._chip_state(_info_key(self.files[index]))
            try:
                chip.configure(
                    text=text, text_color=color,
                    fg_color=mix(color, PALETTE["surface_low"], 0.14),
                )
            except tk.TclError:
                pass

    def _rehighlight(self):
        """Re-apply selection and preview styling across visible items."""
        grid = self.view_mode == "grid"
        items = self._grid_tiles if grid else self._visible_rows
        checks = self._tile_checks if grid else self._row_checks
        for index, widget in list(items.items()):
            if not (0 <= index < len(self.files)):
                continue
            info = self.files[index]
            key = _info_key(info)
            selected = key in self.selected_paths
            preview = (
                self.selected_file is not None
                and _path_key(self.selected_file.path) == key
            )
            try:
                if grid:
                    if selected:
                        border = PALETTE["primary"]
                    elif preview:
                        border = PALETTE["outline"]
                    else:
                        border = PALETTE["outline_variant"]
                    widget.configure(
                        fg_color=_selected_bg() if selected
                        else PALETTE["surface_high"],
                        border_color=border,
                    )
                else:
                    if selected:
                        fg = _selected_bg()
                    elif preview:
                        fg = _preview_bg()
                    else:
                        fg = "transparent"
                    widget.configure(fg_color=fg)
            except tk.TclError:
                pass
            check = checks.get(index)
            if check is not None:
                try:
                    if bool(check.get()) != selected:
                        if selected:
                            check.select()
                        else:
                            check.deselect()
                except tk.TclError:
                    pass

    # --- background date / mismatch check -------------------------------------

    def refresh_mismatch_check(self):
        """Re-run the background date check (e.g. after a batch writes)."""
        if not self.files:
            return
        self._start_mismatch_check()
        self._update_visible_chips()

    def _cancel_mismatch(self):
        if self._mismatch_stop is not None:
            try:
                self._mismatch_stop.set()
            except Exception:
                pass
            self._mismatch_stop = None
        if self._mismatch_poll_id is not None:
            try:
                self.after_cancel(self._mismatch_poll_id)
            except Exception:
                pass
            self._mismatch_poll_id = None
        self._mismatch_polling = False
        self._mismatch_generation += 1

    def _start_mismatch_check(self):
        """Kick off a chunky background read for date-status chips."""
        self._cancel_mismatch()
        self._mismatch.clear()
        self._pending_select_mismatches = False
        self._mismatch_total = len(self.files)
        self._mismatch_done = 0
        available = False
        if self.files and self.engine is not None:
            try:
                available = bool(self.engine.is_available())
            except Exception:
                available = False
        self._mismatch_pending = bool(self.files and available)
        self._update_mismatch_ui()
        if not self._mismatch_pending:
            self._update_visible_chips()
            return

        generation = self._mismatch_generation
        stop = threading.Event()
        self._mismatch_stop = stop
        results: "queue.Queue" = queue.Queue()
        self._mismatch_results = results
        files_snapshot = list(self.files)
        try:
            worker = threading.Thread(
                target=self._mismatch_worker,
                args=(files_snapshot, generation, stop, results),
                daemon=True,
            )
            worker.start()
        except Exception as exc:
            telemetry.capture_exception(exc)
            logger.error("Could not start date check: %s", exc)
            self._mismatch_pending = False
            self._mismatch_stop = None
            self._update_mismatch_ui()
            return
        self._update_visible_chips()
        self._start_mismatch_polling()

    def _mismatch_worker(self, files, generation, stop, results):
        """Worker thread: batch-read metadata and compute row mismatch flags."""
        try:
            for start in range(0, len(files), MISMATCH_CHUNK):
                if stop.is_set():
                    return
                chunk = files[start:start + MISMATCH_CHUNK]
                paths = [info.path for info in chunk]
                try:
                    reader_many = getattr(
                        self.engine, "read_metadata_json_many", None,
                    )
                    if callable(reader_many):
                        metas = reader_many(paths)
                    else:
                        metas = [self.engine.read_metadata_json(path)
                                 for path in paths]
                except Exception as exc:
                    telemetry.capture_exception(exc)
                    logger.warning("Date check metadata read failed: %s", exc)
                    metas = [{} for _ in chunk]
                if not isinstance(metas, list):
                    metas = []
                if len(metas) < len(chunk):
                    metas = list(metas) + [{}] * (len(chunk) - len(metas))
                batch = []
                for info, meta in zip(chunk, metas):
                    try:
                        timestamps = get_timestamp_fields(meta or {})
                        comparison = compare_timestamps(info, timestamps)
                        flags = [entry.get("matches_file_modified")
                                 for entry in comparison.values()]
                        if any(flag is False for flag in flags):
                            mismatch = True
                        elif any(flag is True for flag in flags):
                            mismatch = False
                        else:
                            mismatch = None
                    except Exception:
                        mismatch = None
                    batch.append((_info_key(info), mismatch))
                if stop.is_set():
                    return
                results.put((generation, batch))
        except Exception as exc:
            telemetry.capture_exception(exc)
            logger.error("Date check failed: %s", exc)
        finally:
            try:
                results.put((generation, None))
            except Exception:
                pass

    def _start_mismatch_polling(self):
        if self._mismatch_polling:
            return
        self._mismatch_polling = True
        self._poll_mismatches()

    def _poll_mismatches(self):
        """UI thread: drain mismatch results from the worker."""
        self._mismatch_poll_id = None
        if not self._mismatch_polling:
            return
        try:
            if not self.winfo_exists():
                self._mismatch_polling = False
                return
        except Exception:
            self._mismatch_polling = False
            return

        generation = self._mismatch_generation
        results = self._mismatch_results
        progressed = False
        done = False
        try:
            while True:
                gen, batch = results.get_nowait()
                if gen != generation:
                    continue
                if batch is None:
                    done = True
                    continue
                for key, flag in batch:
                    self._mismatch[key] = flag
                self._mismatch_done += len(batch)
                progressed = True
        except queue.Empty:
            pass
        except Exception as exc:
            telemetry.capture_exception(exc)
            logger.error("Date check poll failed: %s", exc)

        if progressed:
            self._update_visible_chips()
            self._update_mismatch_ui()
        if done:
            self._mismatch_pending = False
            self._mismatch_done = self._mismatch_total
            self._mismatch_polling = False
            self._mismatch_stop = None
            self._update_visible_chips()
            self._update_mismatch_ui()
            if self._pending_select_mismatches:
                self._pending_select_mismatches = False
                self.select_mismatches()
            return
        try:
            self._mismatch_poll_id = self.after(
                MISMATCH_POLL_MS, self._poll_mismatches,
            )
        except Exception:
            self._mismatch_polling = False

    # --- thumbnails (C3) ------------------------------------------------------

    def _request_thumbnail(self, index: int):
        """Queue a thumbnail for a visible image tile unless cached/pending."""
        if not (0 <= index < len(self.files)):
            return
        info = self.files[index]
        if info.kind != "image" or info.extension not in THUMBNAILABLE_EXTENSIONS:
            return

        key = (info.path, info.file_modify_date)
        cached = self._thumb_cache.get(key)
        if cached is not None:
            self._show_thumb(index, cached)
            return
        if key in self._thumb_pending:
            return

        self._thumb_pending.add(key)
        self._ensure_thumb_worker()
        self._thumb_requests.put(key)

    @staticmethod
    def _make_thumbnail(path, size):
        """Downscale an image to `size` with Pillow, or None when unreadable."""
        try:
            from PIL import Image
        except ImportError:
            return None
        try:
            with Image.open(path) as image:
                if image.format == "JPEG":
                    # draft() decodes JPEGs at reduced resolution directly.
                    image.draft("RGB", (size[0] * 4, size[1] * 4))
                image = image.convert("RGB")
                image.thumbnail(size, Image.LANCZOS)
                return image
        except Exception:
            # HEIC and other unsupported formats: caller keeps the icon.
            return None

    def _ensure_thumb_worker(self):
        worker = self._thumb_worker
        if worker is None or not worker.is_alive():
            self._thumb_worker = threading.Thread(
                target=self._thumb_worker_loop, daemon=True,
            )
            self._thumb_worker.start()

    def _thumb_worker_loop(self):
        """Runs off the UI thread: generate thumbnails until told to stop."""
        while True:
            key = self._thumb_requests.get()
            if key is None:
                break
            try:
                path, _modify_date = key
                image = self._make_thumbnail(path, THUMB_SIZE)
            except Exception as exc:
                telemetry.capture_exception(exc)
                logger.warning("Thumbnail worker error: %s", exc)
                image = None
            finally:
                self._thumb_pending.discard(key)
            if image is not None:
                self._thumb_results.put((key, image))

    def _start_thumb_polling(self):
        if self._thumb_polling:
            return
        self._thumb_polling = True
        self._poll_thumbs()

    def _poll_thumbs(self):
        """Runs on the UI thread: cache results and update visible tiles."""
        self._thumb_poll_id = None
        try:
            key, image = self._thumb_results.get_nowait()
        except queue.Empty:
            pass
        except Exception:
            pass
        else:
            self._thumb_cache[key] = image
            # Bound memory: evict oldest entries beyond the cap.
            while len(self._thumb_cache) > THUMB_CACHE_LIMIT:
                self._thumb_cache.pop(next(iter(self._thumb_cache)))
            for index, label in list(self._tile_img_labels.items()):
                if not (0 <= index < len(self.files)):
                    continue
                info = self.files[index]
                if (info.path, info.file_modify_date) == key:
                    self._show_thumb(index, image)

        try:
            if self.view_mode == "grid" and self.winfo_exists():
                self._thumb_poll_id = self.after(150, self._poll_thumbs)
            else:
                # Stop the loop so _start_thumb_polling can restart it when
                # the grid comes back.
                self._thumb_polling = False
        except tk.TclError:
            self._thumb_polling = False
            self._thumb_poll_id = None

    def _show_thumb(self, index: int, image):
        """Point a visible tile's image label at a cached thumbnail."""
        label = self._tile_img_labels.get(index)
        if label is None:
            return
        from utils.icons import _BoundCTkImage
        try:
            label.configure(
                image=_BoundCTkImage(light_image=image, dark_image=image,
                                     size=image.size),
                text="",
            )
        except tk.TclError:
            pass

    # --- empty-state panel ----------------------------------------------------

    def _show_empty(self, text: str):
        if self._empty_label is None:
            self._empty_frame = ctk.CTkFrame(
                self._list_container, fg_color="transparent",
            )
            icon_disc(
                self._empty_frame, "explorer", PALETTE["primary"], size=64,
                bg_key="primary_container", icon_size=30,
                fallback=MEDIA_ICONS.get("other", ""),
            ).pack(pady=(0, 12))
            self._empty_label = ctk.CTkLabel(
                self._empty_frame, text=text,
                text_color=PALETTE["text_muted"],
                font=font(12), justify="center",
            )
            self._empty_label.pack()
        else:
            self._empty_label.configure(text=text)
        try:
            self._empty_frame.place(relx=0.48, rely=0.42, anchor="center")
            self._empty_frame.lift()
        except tk.TclError:
            pass

    def _hide_empty(self):
        if self._empty_label is not None:
            self._empty_frame.place_forget()

    def destroy(self):
        """Stop timers/workers before Tk tears the widget tree down."""
        try:
            self._cancel_mismatch()
        except Exception:
            pass
        for attr in ("_resize_after_id", "_scan_poll_id", "_thumb_poll_id"):
            after_id = getattr(self, attr, None)
            if after_id is not None:
                try:
                    self.after_cancel(after_id)
                except Exception:
                    pass
                setattr(self, attr, None)
        self._thumb_polling = False
        try:
            worker = self._thumb_worker
            if worker is not None and worker.is_alive():
                self._thumb_requests.put(None)
        except Exception:
            pass
        super().destroy()