"""File Explorer page: folder selection, file list, and row selection.

Reports selections through callbacks so the main window stays in charge of
what happens next (status bar, metadata viewer).
"""

from pathlib import Path

import customtkinter as ctk
from tkinter import filedialog

from config import MEDIA_ICONS, PALETTE
from core.scanner import scan_directory
from utils.icons import load_icon

ROW_ICON_SIZE = 18
FOLDER_ICON_SIZE = 18


def format_size(size_bytes: int) -> str:
    """Human-readable file size, e.g. '1.4 GB'."""
    size = float(size_bytes)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size < 1024 or unit == "TB":
            if unit == "B":
                return f"{int(size)} {unit}"
            return f"{size:.1f} {unit}"
        size /= 1024


class FileBrowser(ctk.CTkFrame):
    """Folder card, recursive-scan toggle, and a selectable file list."""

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
        self._rows: dict[Path, ctk.CTkFrame] = {}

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

        name_header = ctk.CTkLabel(
            header, text="FILE NAME", text_color=PALETTE["text_muted"],
            font=("Segoe UI", 10, "bold"),
        )
        name_header.pack(side="left")

        size_header = ctk.CTkLabel(
            header, text="SIZE", text_color=PALETTE["text_muted"],
            font=("Segoe UI", 10, "bold"),
        )
        size_header.pack(side="right")

        self.list_frame = ctk.CTkScrollableFrame(
            self.list_card, fg_color="transparent"
        )
        self.list_frame.pack(fill="both", expand=True, padx=8, pady=(0, 8))

        self.empty_label = ctk.CTkLabel(
            self.list_frame,
            text="Select a folder to browse its media files.",
            text_color=PALETTE["text_muted"],
        )
        self.empty_label.pack(pady=24)

    # --- behavior -----------------------------------------------------------

    def _browse(self):
        folder = filedialog.askdirectory(title="Select media folder")
        if folder:
            self.load_folder(folder)

    def _on_recursive_toggled(self):
        if self.current_folder is not None:
            self.load_folder(self.current_folder)

    def load_folder(self, path):
        """Scan `path` and populate the file list."""
        self.current_folder = Path(path)
        self.selected_file = None
        self._clear_rows()

        self.folder_label.configure(
            text=str(self.current_folder),
            text_color=PALETTE["text"],
        )

        files = scan_directory(self.current_folder, recursive=self.recursive_var.get())
        self.files = files
        for info in files:
            self._add_row(info)

        if files:
            self.empty_label.pack_forget()
        else:
            self.empty_label.configure(text="No media files found in this folder.")
            self.empty_label.pack(pady=24)

        if self.on_files_changed is not None:
            self.on_files_changed(len(files))

    def _clear_rows(self):
        for row in self._rows.values():
            row.destroy()
        self._rows.clear()
        self.files = []
        self.empty_label.configure(text="Select a folder to browse its media files.")

    def _add_row(self, info):
        row = ctk.CTkFrame(self.list_frame, fg_color="transparent", corner_radius=8)
        row.pack(fill="x", pady=1)

        icon_widget = None
        icon = load_icon(
            info.kind if info.kind in ("image", "video") else "file",
            PALETTE["accent"],
            ROW_ICON_SIZE,
        )
        if icon is not None:
            icon_widget = ctk.CTkLabel(row, image=icon, text="")
            icon_widget.pack(side="left", padx=(8, 8), pady=6)
        else:
            # Fallback: emoji glyph keeps rows readable without assets.
            icon_widget = ctk.CTkLabel(
                row, text=MEDIA_ICONS.get(info.kind, MEDIA_ICONS["other"]),
                font=("Segoe UI", 13), width=24,
            )
            icon_widget.pack(side="left", padx=(8, 6), pady=7)

        name = ctk.CTkLabel(
            row, text=info.name, anchor="w", text_color=PALETTE["text"],
            font=("Segoe UI", 12),
        )
        name.pack(side="left", fill="x", expand=True)

        size = ctk.CTkLabel(
            row, text=format_size(info.size_bytes),
            text_color=PALETTE["text_muted"], font=("Segoe UI", 11),
        )
        size.pack(side="right", padx=(6, 12))

        # Children swallow clicks, so bind the click on every widget in the row.
        for widget in (row, icon_widget, name, size):
            widget.bind("<Button-1>", lambda _event, f=info: self._select(f))

        self._rows[info.path] = row

    def _select(self, info):
        """Highlight the clicked row and notify the main window."""
        previous = self._rows.get(self.selected_file.path) if self.selected_file else None
        if previous is not None:
            previous.configure(fg_color="transparent")

        self.selected_file = info
        self._rows[info.path].configure(fg_color=PALETTE["border"])

        if self.on_file_selected is not None:
            self.on_file_selected(info)