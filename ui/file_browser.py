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


def _selected_bg() -> str:
    """Amber-tinted row highlight derived from the live palette."""
    return mix(PALETTE["primary"], PALETTE["surface_low"], 0.16)


def _hover_bg() -> str:
    return PALETTE["surface_high"]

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
                 view: str = "list"):
        super().__init__(master, fg_color="transparent")
        self.on_file_selected = on_file_selected
        self.on_files_changed = on_files_changed
        self.on_view_change = on_view_change
        self.recursive_default = recursive_default
        self.view_mode = view if view in EXPLORER_VIEWS else "list"

        self.current_folder: "Path | None" = None
        self.selected_file = None
        # Last scan's FileInfo objects; the Monitor page batches over this list.
        self.files: list = []

        # Background-scan state: load_folder runs the scan on a worker and
        # polls the result here. `_scan_generation` marks which scan is
        # current so rapid Browse/toggle clicks drop stale results.
        self._scan_generation = 0
        self._scan_results: "queue.Queue" = queue.Queue()

        # Virtualization state: index -> widget for the visible slice.
        self._visible_rows: dict[int, ctk.CTkFrame] = {}
        self._grid_tiles: dict[int, ctk.CTkFrame] = {}
        self._tile_img_labels: dict[int, ctk.CTkLabel] = {}
        self._render_range = (0, 0)
        self._grid_range = (0, 0)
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

        self._build_folder_card()
        self._build_list_card()
        self._apply_view_mode_widgets()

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
        self.file_name_header.pack(side="left")

        # Right group, packed right-to-left so column labels stay aligned
        # with the row values; the view toggle sits left of the columns.
        self.size_header = ctk.CTkLabel(
            header, text="SIZE", text_color=PALETTE["text_muted"],
            font=header_font, width=64,
        )
        self.size_header.pack(side="right", padx=(0, 16))

        self.modified_header = ctk.CTkLabel(
            header, text="MODIFIED", text_color=PALETTE["text_muted"],
            font=header_font, width=120,
        )
        self.modified_header.pack(side="right", padx=(0, 12))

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
        self.view_toggle.pack(side="right", padx=(8, 0))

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

        self.list_window.bind("<Configure>", self._on_window_configure)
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
        self._destroy_all_items()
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
        try:
            generation, files = self._scan_results.get_nowait()
        except queue.Empty:
            try:
                if self.winfo_exists():
                    self.after(60, self._poll_scan)
            except Exception:
                pass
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

        self.folder_label.configure(
            text=str(self.current_folder),
            text_color=PALETTE["text"],
        )

        if self.files:
            self._hide_empty()
        else:
            self._show_empty("No media files found in this folder.")

        self._update_scroll_region()
        self._refresh_view()
        if self.view_mode == "grid":
            self._start_thumb_polling()

        if self.on_files_changed is not None:
            self.on_files_changed(len(self.files))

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
        if self.view_mode == "grid":
            for widget in (self.file_name_header, self.modified_header,
                           self.size_header):
                widget.pack_forget()
        else:
            self.file_name_header.pack(side="left")
            self.modified_header.pack(side="right", padx=(0, 12))
            self.size_header.pack(side="right", padx=(0, 16))

    # --- item lifecycle --------------------------------------------------------

    def _destroy_all_items(self):
        for row in self._visible_rows.values():
            row.destroy()
        self._visible_rows.clear()
        for tile in self._grid_tiles.values():
            tile.destroy()
        self._grid_tiles.clear()
        self._tile_img_labels.clear()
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
        try:
            self.list_canvas.configure(
                scrollregion=(0, 0, width, height),
                # Unit = 1px so yview_scroll clamps exactly at the bottom;
                # larger increments let Tk overshoot the last row.
                yscrollincrement=1,
            )
            # The canvas window frame clips its children: a frame left at
            # its natural size (200px) hides every row/tile placed below it.
            # Force the item to the full content size so nothing clips.
            self.list_canvas.itemconfigure(
                self._window_id, width=width, height=height,
            )
        except tk.TclError:
            pass

    def _on_window_configure(self, _event):
        # The window frame's size changed; refresh the visible slice.
        self._refresh_view()

    def _on_canvas_configure(self, event):
        # Resize/maximize: items carry the width they were created with, so
        # destroy the visible slice and re-render at the new size.
        try:
            self.list_canvas.itemconfigure(self._window_id, width=event.width)
        except tk.TclError:
            return
        self._update_scroll_region()
        self._destroy_all_items()
        self._refresh_view()

    def _on_scroll_set(self, first, last):
        self.list_scroll.set(first, last)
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
                    self.after(60, self._refresh_list)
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

        # Drop rows that scrolled out of view.
        for index in [i for i in self._visible_rows if i < start or i >= end]:
            self._visible_rows.pop(index).destroy()

        for index in range(start, end):
            if index not in self._visible_rows:
                self._visible_rows[index] = self._create_row(index)

        self._render_range = (start, end)

    def _refresh_grid(self):
        canvas_height = self.list_canvas.winfo_height()
        if canvas_height <= 2:
            if self.files:
                try:
                    self.after(60, self._refresh_grid)
                except tk.TclError:
                    pass
            return

        total = len(self.files)
        if total == 0:
            return

        cols = self._grid_columns()
        stride = (TILE_HEIGHT + TILE_GAP) * self._scaling()
        total_rows = math.ceil(total / cols)

        ytop = self.list_canvas.canvasy(0)
        ybot = self.list_canvas.canvasy(canvas_height)

        first_row = max(0, int(ytop // stride) - TILE_OVERSCAN_ROWS)
        last_row = min(total_rows, int(ybot // stride) + 1 + TILE_OVERSCAN_ROWS)

        start = first_row * cols
        end = min(total, last_row * cols)

        if (start, end) == self._grid_range:
            return

        # Drop tiles that scrolled out of view.
        for index in [i for i in self._grid_tiles if i < start or i >= end]:
            self._grid_tiles.pop(index).destroy()
            self._tile_img_labels.pop(index, None)

        for index in range(start, end):
            if index not in self._grid_tiles:
                self._grid_tiles[index] = self._create_tile(index, cols)

        self._grid_range = (start, end)

    def _create_row(self, index: int) -> ctk.CTkFrame:
        info = self.files[index]
        selected = (
            self.selected_file is not None
            and self.selected_file.path == info.path
        )
        # CTk widgets take width/height in the constructor, not in place().
        # Disable pack propagation so the frame keeps its configured height
        # instead of shrinking to the labels' requested size; relwidth fills
        # the canvas window regardless of DPI scaling.
        row = ctk.CTkFrame(
            self.list_window,
            fg_color=_selected_bg() if selected else "transparent",
            corner_radius=14,
            width=1,
            height=ROW_HEIGHT,
        )
        row.pack_propagate(False)
        row.place(x=0, y=index * ROW_HEIGHT, relwidth=1.0)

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
        icon_widget.pack(side="left", padx=(8, 10))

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

        # Children swallow clicks and wheel events, so bind every widget.
        for widget in (row, icon_widget, name, size, modified):
            widget.bind("<Button-1>", lambda _event, i=index: self._select_index(i))
            widget.bind("<MouseWheel>", self._on_wheel)
            widget.bind("<Button-4>", self._on_wheel)
            widget.bind("<Button-5>", self._on_wheel)

        return row

    def _create_tile(self, index: int, cols: int) -> ctk.CTkFrame:
        info = self.files[index]
        row_index, col = divmod(index, cols)
        selected = (
            self.selected_file is not None
            and self.selected_file.path == info.path
        )
        tile = ctk.CTkFrame(
            self.list_window,
            fg_color=_selected_bg() if selected else PALETTE["surface_high"],
            corner_radius=RADIUS_MD,
            border_width=1,
            border_color=PALETTE["primary"] if selected
            else PALETTE["outline_variant"],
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

        self._request_thumbnail(index)

        for widget in (tile, thumb_label, name, meta):
            widget.bind("<Button-1>", lambda _event, i=index: self._select_index(i))
            widget.bind("<MouseWheel>", self._on_wheel)
            widget.bind("<Button-4>", self._on_wheel)
            widget.bind("<Button-5>", self._on_wheel)

        return tile

    # --- selection -----------------------------------------------------------

    def _select_index(self, index: int):
        """Highlight the clicked row/tile and notify the main window."""
        if not (0 <= index < len(self.files)):
            return
        self.selected_file = self.files[index]
        self._rehighlight()
        if self.on_file_selected is not None:
            self.on_file_selected(self.selected_file)

    def _rehighlight(self):
        """Re-apply the selection highlight from state across visible items."""
        if self.view_mode == "grid":
            items = self._grid_tiles
        else:
            items = self._visible_rows
        for index, widget in list(items.items()):
            if not (0 <= index < len(self.files)):
                continue
            info = self.files[index]
            selected = (
                self.selected_file is not None
                and self.selected_file.path == info.path
            )
            try:
                if self.view_mode == "grid":
                    widget.configure(
                        fg_color=_selected_bg() if selected
                        else PALETTE["surface_high"],
                        border_color=PALETTE["primary"] if selected
                        else PALETTE["outline_variant"],
                    )
                else:
                    widget.configure(
                        fg_color=_selected_bg() if selected else "transparent"
                    )
            except tk.TclError:
                pass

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
                self.after(150, self._poll_thumbs)
            else:
                # Stop the loop so _start_thumb_polling can restart it when
                # the grid comes back.
                self._thumb_polling = False
        except tk.TclError:
            self._thumb_polling = False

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