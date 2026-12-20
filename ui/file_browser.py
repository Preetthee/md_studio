"""File Explorer page: folder selection, virtualized file list, selection.

The list is virtualized (C2): only the visible rows plus a small overscan
exist as widgets at any time, so folders with thousands of files stay fast
and window resize/maximize stays cheap (previously every row was a heavy
widget tree, which made resizes glitch and lag). Rows are placed inside a
canvas window; scrolling and resizing re-render only the visible slice, and
the selection highlight is re-applied from state so it survives re-renders.

Reports selections through callbacks so the main window stays in charge of
what happens next (status bar, metadata viewer).
"""

import tkinter as tk

import customtkinter as ctk
from tkinter import filedialog

from config import MEDIA_ICONS, PALETTE
from core.scanner import scan_directory
from utils.icons import load_icon

ROW_ICON_SIZE = 18
FOLDER_ICON_SIZE = 18

# Virtual-list geometry. Rows are fixed-height and placed on a canvas.
ROW_HEIGHT = 34
ROW_OVERSCAN = 6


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


class FileBrowser(ctk.CTkFrame):
    """Folder card, recursive-scan toggle, and a virtualized file list."""

    def __init__(self, master, on_file_selected=None, on_files_changed=None,
                 recursive_default: bool = False):
        super().__init__(master, fg_color="transparent")
        self.on_file_selected = on_file_selected
        self.on_files_changed = on_files_changed
        self.recursive_default = recursive_default

        self.current_folder: "Path | None" = None
        self.selected_file = None
        # Last scan's FileInfo objects; the Monitor page batches over this list.
        self.files: list = []

        # Virtualization state: index -> row widget for the visible slice.
        self._visible_rows: dict[int, ctk.CTkFrame] = {}
        self._render_range = (0, 0)
        self._empty_label = None

        self._build_folder_card()
        self._build_list_card()

    # --- construction -------------------------------------------------------

    def _build_folder_card(self):
        card = ctk.CTkFrame(self, fg_color=PALETTE["card"], corner_radius=10)
        card.pack(fill="x", pady=(0, 12))

        row = ctk.CTkFrame(card, fg_color="transparent")
        row.pack(fill="x", padx=14, pady=(12, 4))

        folder_icon = load_icon("explorer", PALETTE["text_muted"], FOLDER_ICON_SIZE)
        if folder_icon is not None:
            self.folder_icon = ctk.CTkLabel(row, image=folder_icon, text="")
            self.folder_icon.pack(side="left", padx=(0, 8))
        else:
            self.folder_icon = None

        self.folder_label = ctk.CTkLabel(
            row,
            text="No folder selected",
            text_color=PALETTE["text_muted"],
            anchor="w",
            font=("Segoe UI", 12),
        )
        self.folder_label.pack(side="left")

        browse_button = ctk.CTkButton(
            row,
            text="Browse",
            width=80,
            height=30,
            corner_radius=8,
            fg_color=PALETTE["accent"],
            hover_color="#2f6fd4",
            command=self._browse,
        )
        browse_button.pack(side="right")

        self.recursive_var = ctk.BooleanVar(value=self.recursive_default)
        self.recursive_check = ctk.CTkCheckBox(
            card,
            text="Include subfolders",
            variable=self.recursive_var,
            fg_color=PALETTE["accent"],
            text_color=PALETTE["text_muted"],
            command=self._on_recursive_toggled,
        )
        self.recursive_check.pack(anchor="w", padx=14, pady=(0, 12))

    def _build_list_card(self):
        self.list_card = ctk.CTkFrame(self, fg_color=PALETTE["card"], corner_radius=10)
        self.list_card.pack(fill="both", expand=True)

        header = ctk.CTkFrame(self.list_card, fg_color="transparent")
        header.pack(fill="x", padx=16, pady=(12, 4))

        ctk.CTkLabel(
            header, text="FILE NAME", text_color=PALETTE["text_muted"],
            font=("Segoe UI", 10, "bold"),
        ).pack(side="left")

        # Fixed-width columns keep rows aligned at any window size.
        ctk.CTkLabel(
            header, text="MODIFIED", text_color=PALETTE["text_muted"],
            font=("Segoe UI", 10, "bold"), width=120,
        ).pack(side="right", padx=(8, 16))

        ctk.CTkLabel(
            header, text="SIZE", text_color=PALETTE["text_muted"],
            font=("Segoe UI", 10, "bold"), width=64,
        ).pack(side="right")

        container = ctk.CTkFrame(self.list_card, fg_color="transparent")
        container.pack(fill="both", expand=True, padx=(8, 4), pady=(0, 8))

        self.list_canvas = tk.Canvas(
            container, highlightthickness=0, bd=0, bg=PALETTE["card"],
        )
        self.list_scroll = ctk.CTkScrollbar(
            container, command=self.list_canvas.yview,
        )
        self.list_canvas.configure(yscrollcommand=self._on_scroll_set)

        self.list_scroll.pack(side="right", fill="y")
        self.list_canvas.pack(side="left", fill="both", expand=True)

        # Rows live inside this window frame, placed at fixed y offsets.
        self.list_window = ctk.CTkFrame(self.list_canvas, fg_color="transparent")
        self._window_id = self.list_canvas.create_window(
            (0, 0), window=self.list_window, anchor="nw",
        )

        self.list_window.bind("<Configure>", self._on_window_configure)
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
        """Scan `path` and populate the virtualized file list."""
        from pathlib import Path
        self.current_folder = Path(path)
        self.selected_file = None
        self._clear_rows()

        self.folder_label.configure(
            text=str(self.current_folder),
            text_color=PALETTE["text"],
        )

        files = scan_directory(self.current_folder, recursive=self.recursive_var.get())
        self.files = files

        if files:
            self._hide_empty()
        else:
            self._show_empty("No media files found in this folder.")

        self._update_scroll_region()
        self._render_range = (-1, -1)  # force the next refresh
        self._refresh_view()

        if self.on_files_changed is not None:
            self.on_files_changed(len(files))

    def _clear_rows(self):
        for row in self._visible_rows.values():
            row.destroy()
        self._visible_rows.clear()
        self._render_range = (0, 0)
        self.files = []

    # --- virtualization ------------------------------------------------------

    def _total_height(self) -> int:
        return len(self.files) * ROW_HEIGHT

    def _update_scroll_region(self):
        width = max(1, self.list_canvas.winfo_width())
        height = max(1, self._total_height())
        try:
            self.list_canvas.configure(scrollregion=(0, 0, width, height))
        except tk.TclError:
            pass

    def _on_window_configure(self, _event):
        # The window frame's size changed; refresh the visible slice.
        self._refresh_view()

    def _on_canvas_configure(self, event):
        # Resize/maximize: rows carry the width they were created with, so
        # destroy the visible slice and re-render at the new size.
        try:
            self.list_canvas.itemconfigure(self._window_id, width=event.width)
        except tk.TclError:
            return
        self._update_scroll_region()
        self._destroy_all_rows()
        self._refresh_view()

    def _on_scroll_set(self, first, last):
        self.list_scroll.set(first, last)
        self._refresh_view()

    def _on_wheel(self, event):
        if getattr(event, "num", 0) == 4:
            direction = -1
        elif getattr(event, "num", 0) == 5:
            direction = 1
        else:
            direction = -1 if event.delta > 0 else 1
        self.list_canvas.yview_scroll(direction, "units")

    def _refresh_view(self):
        """Create/destroy row widgets for the visible slice only."""
        canvas_height = self.list_canvas.winfo_height()
        if canvas_height <= 2:
            # Not laid out yet (startup/rebuild); retry once mapped.
            if self.files:
                self.after(60, self._refresh_view)
            return

        total = len(self.files)
        if total == 0:
            return

        ytop = self.list_canvas.canvasy(0)
        ybot = self.list_canvas.canvasy(canvas_height)

        start = max(0, int(ytop // ROW_HEIGHT) - ROW_OVERSCAN)
        end = min(total, int(ybot // ROW_HEIGHT) + 1 + ROW_OVERSCAN)

        if (start, end) == self._render_range:
            return

        # Drop rows that scrolled out of view.
        for index in [i for i in self._visible_rows if i < start or i >= end]:
            self._visible_rows.pop(index).destroy()

        width = max(1, self.list_canvas.winfo_width())
        for index in range(start, end):
            if index not in self._visible_rows:
                self._visible_rows[index] = self._create_row(index, width)

        self._render_range = (start, end)

    def _destroy_all_rows(self):
        for row in self._visible_rows.values():
            row.destroy()
        self._visible_rows.clear()
        self._render_range = (-1, -1)

    def _create_row(self, index: int, width: int) -> ctk.CTkFrame:
        info = self.files[index]
        selected = (
            self.selected_file is not None
            and self.selected_file.path == info.path
        )
        # CTk widgets take width/height in the constructor, not in place().
        row = ctk.CTkFrame(
            self.list_window,
            fg_color=PALETTE["border"] if selected else "transparent",
            corner_radius=8,
            width=width,
            height=ROW_HEIGHT,
        )
        row.place(x=0, y=index * ROW_HEIGHT)

        icon_widget = None
        icon = load_icon(
            info.kind if info.kind in ("image", "video") else "file",
            PALETTE["accent"],
            ROW_ICON_SIZE,
        )
        if icon is not None:
            icon_widget = ctk.CTkLabel(row, image=icon, text="")
            icon_widget.pack(side="left", padx=(10, 8))
        else:
            # Fallback: emoji glyph keeps rows readable without assets.
            icon_widget = ctk.CTkLabel(
                row, text=MEDIA_ICONS.get(info.kind, MEDIA_ICONS["other"]),
                font=("Segoe UI", 13), width=24,
            )
            icon_widget.pack(side="left", padx=(8, 6))

        name = ctk.CTkLabel(
            row, text=info.name, anchor="w", text_color=PALETTE["text"],
            font=("Segoe UI", 12),
        )
        name.pack(side="left", fill="x", expand=True)

        size = ctk.CTkLabel(
            row, text=format_size(info.size_bytes), width=64,
            text_color=PALETTE["text_muted"], font=("Segoe UI", 11),
        )
        size.pack(side="right", padx=(6, 16))

        modified = ctk.CTkLabel(
            row, text=_format_date(info.file_modify_date), width=120,
            text_color=PALETTE["text_muted"], font=("Segoe UI", 11),
        )
        modified.pack(side="right", padx=(6, 12))

        # Children swallow clicks and wheel events, so bind every widget.
        for widget in (row, icon_widget, name, size, modified):
            widget.bind("<Button-1>", lambda _event, i=index: self._select_index(i))
            widget.bind("<MouseWheel>", self._on_wheel)
            widget.bind("<Button-4>", self._on_wheel)
            widget.bind("<Button-5>", self._on_wheel)

        return row

    # --- selection -----------------------------------------------------------

    def _select_index(self, index: int):
        """Highlight the clicked row and notify the main window."""
        if self.selected_file is not None:
            for i, info in ((i, self.files[i]) for i in self._visible_rows):
                if info.path == self.selected_file.path:
                    self._visible_rows[i].configure(fg_color="transparent")

        self.selected_file = self.files[index]
        row = self._visible_rows.get(index)
        if row is not None:
            row.configure(fg_color=PALETTE["border"])

        if self.on_file_selected is not None:
            self.on_file_selected(self.selected_file)

    # --- empty-state label ----------------------------------------------------

    def _show_empty(self, text: str):
        if self._empty_label is None:
            self._empty_label = ctk.CTkLabel(
                self.list_window, text=text,
                text_color=PALETTE["text_muted"],
            )
        else:
            self._empty_label.configure(text=text)
        self._empty_label.place(x=16, y=20)

    def _hide_empty(self):
        if self._empty_label is not None:
            self._empty_label.place_forget()