"""MD Studio for Android — Kivy port of the core flow (Phase F).

Single-purpose mobile app, deliberately narrower than the desktop build:
grant all-files access, pick a folder, review its media files with filesystem
vs embedded dates, and batch-fix timestamps from the filesystem date. Every
decision is delegated to androidui.flow and the shared core/ logic; this
module only draws widgets and moves work between threads.

Scanning and metadata reads run on worker threads and land on the UI thread
through Clock.schedule_once (Kivy's clock dispatch is thread-safe); batch
execution reuses core.processor.BatchProcessor with its events queue, polled
by a Clock interval so the progress UI never blocks. A finished batch and a
finished restore both notify the MediaStore so gallery apps pick the new
dates up immediately.

The UI layer follows the desktop palettes from config (dark + light themes,
switchable in Settings) and keeps a Material-style layout: card rows with
leading media tiles, filter chips, a search field, per-file detail popups,
and the restore-backups flow that mirrors ui/monitor_panel.py.

Kivy is only present inside the APK build; main.py dispatches on
config.IS_ANDROID, so this module is never imported on desktop.
"""

import queue
import threading

from kivy.app import App
from kivy.clock import Clock
from kivy.metrics import dp
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.gridlayout import GridLayout
from kivy.uix.label import Label
from kivy.uix.progressbar import ProgressBar
from kivy.uix.screenmanager import Screen, ScreenManager
from kivy.uix.scrollview import ScrollView
from kivy.uix.textinput import TextInput
from kivy.uix.togglebutton import ToggleButton
from kivy.utils import get_color_from_hex

import config
from androidui import flow
from config import IS_ANDROID, PALETTE
from core.engines import ENGINE_LABELS, create_engine
from core.metadata import TIMESTAMP_FIELDS
from core.processor import (
    FILE_CREATE_SOURCE,
    FILE_MODIFY_SOURCE,
    BatchJob,
    BatchProcessor,
    find_backups,
    restore_backups,
)
from utils.settings import load_settings, save_settings
from utils import logger as app_logger


# --- styling helpers ----------------------------------------------------------


def col(key: str):
    """Live palette entry as a Kivy RGBA tuple."""
    return get_color_from_hex(PALETTE[key])


def flat_button(text: str, color_key: str = "card", on_release=None,
                text_color: str = "text", **kwargs) -> Button:
    """A flat, palette-coloured button (no default grey gradient)."""
    button = Button(text=text, background_normal="", background_down="",
                    background_color=col(color_key), color=col(text_color),
                    **kwargs)
    if on_release is not None:
        button.bind(on_release=on_release)
    return button


def muted_label(text: str = "", size: int = 13) -> Label:
    label = Label(text=text, color=col("text_muted"), font_size=size,
                  halign="left", valign="middle", shorten=True)
    label.bind(size=label.setter("text_size"))
    return label


def label_line(text: str, color_key: str = "text", size: int = 13) -> Label:
    """A palette-coloured label, left-aligned and width-aware."""
    label = Label(text=text, color=col(color_key), font_size=size,
                  halign="left", valign="middle")
    label.bind(size=label.setter("text_size"))
    return label


def paint(widget, color_key: str, border: bool = False) -> None:
    """Fill a widget's background with a live palette colour.

    BoxLayout and friends draw nothing without a background *image*, so
    background_color alone would be invisible; a canvas.before Color +
    Rectangle is the reliable way, kept in sync on move/resize. With
    `border`, a thin palette border line is drawn around the fill.
    """
    from kivy.graphics import Color, Line, Rectangle

    rect = Rectangle(pos=widget.pos, size=widget.size)
    widget.canvas.before.add(Color(*col(color_key)))
    widget.canvas.before.add(rect)
    line = None
    if border:
        line = Line(rectangle=(widget.x - 1, widget.y - 1,
                               widget.width + 2, widget.height + 2),
                    width=1)
        widget.canvas.before.add(Color(*col("border")))
        widget.canvas.before.add(line)

    def _sync(_instance, _value=None):
        rect.pos = widget.pos
        rect.size = widget.size
        if line is not None:
            line.rectangle = (widget.x - 1, widget.y - 1,
                              widget.width + 2, widget.height + 2)

    widget.bind(pos=_sync, size=_sync)


def style_toggle(button: ToggleButton, label_fn=None) -> ToggleButton:
    """Make a ToggleButton look like a Material chip pill.

    `label_fn(state) -> str` optionally rewrites the button text per state.
    """
    def _apply(*_):
        if button.state == "down":
            button.background_color = col("accent")
            button.color = col("on_accent")
        else:
            button.background_color = col("card")
            button.color = col("text_muted")
        if label_fn is not None:
            button.text = label_fn(button.state)

    button.background_normal = ""
    button.background_down = ""
    button.bind(state=_apply)
    _apply()
    return button


def make_popup(title: str, content, size_hint=(0.92, 0.72)):
    """A palette-styled modal Popup with no image background."""
    from kivy.uix.popup import Popup

    return Popup(title=title, content=content, size_hint=size_hint,
                 auto_dismiss=False, background="",
                 background_color=col("bg"), title_color=col("accent"),
                 separator_color=col("border"), title_align="left")


def info_block(rows: "list[tuple[str, str, str]]") -> BoxLayout:
    """Rows of (caption, value, color_key) rendered as label pairs."""
    box = BoxLayout(orientation="vertical", size_hint_y=None,
                    spacing=dp(8), padding=(dp(4), dp(4)))
    box.bind(minimum_height=box.setter("height"))
    for caption, value, color_key in rows:
        pair = BoxLayout(orientation="vertical", size_hint_y=None,
                         height=dp(40), spacing=dp(2))
        pair.bind(minimum_height=pair.setter("height"))
        pair.add_widget(muted_label(caption, size=11))
        pair.add_widget(label_line(value, color_key=color_key, size=14))
        box.add_widget(pair)
    return box


# --- Android platform helpers ---------------------------------------------------


def all_files_access_granted() -> bool:
    """True when the app may read all shared storage.

    On Android 11+ this means MANAGE_EXTERNAL_STORAGE ("All files access");
    on older releases the install-time storage permissions suffice. Any
    non-Android context reports True so shared helpers stay usable.
    """
    if not IS_ANDROID:
        return True
    try:
        from jnius import autoclass

        Environment = autoclass("android.os.Environment")
        BuildVersion = autoclass("android.os.Build$VERSION")
        if BuildVersion.SDK_INT >= 30:
            return bool(Environment.isExternalStorageManager())
        return True
    except Exception:
        return True


def open_all_files_settings() -> None:
    """Open the system's All-files-access page for this app."""
    if not IS_ANDROID:
        return
    from jnius import autoclass

    Intent = autoclass("android.content.Intent")
    Uri = autoclass("android.net.Uri")
    Settings = autoclass("android.provider.Settings")
    PythonActivity = autoclass("org.kivy.android.PythonActivity")
    activity = PythonActivity.mActivity
    uri = Uri.parse("package:" + activity.getPackageName())
    activity.startActivity(Intent(Settings.ACTION_MANAGE_APP_ALL_FILES_ACCESS_PERMISSION, uri))


def storage_root() -> str:
    """The primary shared-storage folder ("/storage/emulated/0" on phones)."""
    if IS_ANDROID:
        from android.storage import primary_external_storage_path

        return primary_external_storage_path()
    from pathlib import Path

    return str(Path.home())


def media_rescan(paths) -> None:
    """Ask the MediaStore to re-index `paths` so galleries refresh.

    After writing metadata, Google Photos and other gallery apps keep
    showing the old date until the MediaStore re-scans the file. The
    scanner call is fire-and-forget; any failure is silently ignored —
    the fix itself already succeeded on disk.
    """
    if not IS_ANDROID or not paths:
        return
    try:
        from jnius import autoclass, cast

        PythonActivity = autoclass("org.kivy.android.PythonActivity")
        Scanner = autoclass("android.media.MediaScannerConnection")
        java_paths = cast([str(p) for p in paths], "[Ljava.lang.String;")
        Scanner.scanFile(PythonActivity.mActivity, java_paths, None, None)
    except Exception:
        pass


# --- screens ---------------------------------------------------------------------


class PermissionScreen(Screen):
    """Gate shown until All-files access is granted (Android 11+)."""

    def __init__(self, app):
        super().__init__(name="permission")
        self.app = app

        root = BoxLayout(orientation="vertical", padding=(dp(24), dp(24)),
                         spacing=dp(18))
        paint(root, "bg")

        root.add_widget(Label(text=config.APP_NAME, font_size=30,
                              color=col("accent"), size_hint_y=None,
                              height=dp(44)))
        root.add_widget(Label(text="Fix wrong photo and video dates",
                              color=col("text_muted"), font_size=14,
                              size_hint_y=None, height=dp(22),
                              halign="left"))

        card = BoxLayout(orientation="vertical", size_hint_y=None,
                         height=dp(190), padding=(dp(16), dp(14)),
                         spacing=dp(8))
        paint(card, "card", border=True)
        card.add_widget(label_line(
            "MD Studio reads your media from shared storage.", size=15))
        card.add_widget(label_line(
            "On Android 11 and newer it needs “All files access”. "
            "Tap below, enable the toggle for MD Studio, then come back "
            "and continue.", color_key="text_muted", size=13))
        root.add_widget(card)

        root.add_widget(flat_button("Grant access", "accent",
                                    text_color="on_accent",
                                    on_release=lambda *_: open_all_files_settings(),
                                    size_hint_y=None, height=dp(52)))
        root.add_widget(flat_button("I granted it — continue", "card",
                                    on_release=self._continue,
                                    size_hint_y=None, height=dp(52)))
        self.add_widget(root)

    def _continue(self, *_):
        if all_files_access_granted():
            self.app.goto("picker")


class FolderPickerScreen(Screen):
    """Folder navigation over shared storage with quick access + recents.

    A native folder-picker dialog would need the SAF integration; with All
    files access the plain os-level navigation in androidui.flow is enough
    for the core flow, and it keeps pathlib working everywhere. Standard
    storage folders (DCIM, Pictures, …) are offered as one-tap shortcuts,
    and recently opened folders persist across launches.
    """

    def __init__(self, app):
        super().__init__(name="picker")
        self.app = app
        self.current = storage_root()

        root = BoxLayout(orientation="vertical")
        paint(root, "bg")

        header = BoxLayout(size_hint_y=None, height=dp(52), spacing=dp(8),
                           padding=(dp(14), 0))
        header.add_widget(Label(text=config.APP_NAME, font_size=20,
                                color=col("accent"), halign="left",
                                valign="middle"))
        header.add_widget(flat_button("History", "card", font_size=12,
                                      on_release=self._open_history,
                                      size_hint_x=None, width=dp(76)))
        # Text labels only: Kivy's bundled Roboto lacks emoji/symbol glyphs
        # (gear, arrows, folder, check), which rendered as tofu boxes on the
        # phone. Plain words are readable on every device.
        settings_btn = flat_button("Settings", "card", font_size=11,
                                   on_release=self._open_settings,
                                   size_hint_x=None, width=dp(72))
        header.add_widget(settings_btn)
        root.add_widget(header)

        nav = BoxLayout(size_hint_y=None, height=dp(40), spacing=dp(8),
                        padding=(dp(10), 0))
        self.back_btn = flat_button("Up", "card", font_size=12,
                                    on_release=self._go_up,
                                    size_hint_x=None, width=dp(44))
        self.path_label = muted_label(size=12)
        nav.add_widget(self.back_btn)
        nav.add_widget(self.path_label)
        root.add_widget(nav)

        scroll = ScrollView()
        body = BoxLayout(orientation="vertical", size_hint_y=None,
                         spacing=dp(14), padding=(dp(12), dp(6)))
        body.bind(minimum_height=body.setter("height"))
        self.body = body
        scroll.add_widget(body)
        root.add_widget(scroll)

        self.open_btn = flat_button("Open this folder", "accent",
                                    text_color="on_accent",
                                    on_release=self._open,
                                    size_hint_y=None, height=dp(54))
        root.add_widget(self.open_btn)
        self.add_widget(root)
        self.populate()

    # --- navigation ---------------------------------------------------------

    def on_enter(self):
        """Refresh whenever the screen becomes current (returning from Files)."""
        self.populate()

    def _open_settings(self, *_):
        self.app.goto("settings")

    def _open_history(self, *_):
        self.app.goto("history")

    def navigate(self, path):
        self.current = path
        self.populate()

    def _go_up(self, *_):
        parent = flow.parent_folder(self.current)
        if parent is not None:
            self.navigate(str(parent))

    def _open(self, *_):
        self.app.open_folder(self.current)

    def populate(self):
        self.path_label.text = self.current
        self.body.clear_widgets()

        quick = flow.quick_access(self.current)
        if quick:
            self.body.add_widget(muted_label("QUICK ACCESS", size=11))
            grid = GridLayout(cols=2, size_hint_y=None, spacing=dp(6),
                              row_force_default=True, row_default_height=dp(44))
            grid.bind(minimum_height=grid.setter("height"))
            for name, path in quick:
                grid.add_widget(flat_button(name, "card",
                                            on_release=lambda *_, p=path:
                                            self.navigate(p)))
            self.body.add_widget(grid)

        recent = [item for item in self.app.settings.get("recent_folders", [])]
        recent = [item for item in recent if _is_dir(item)]
        if recent:
            self.body.add_widget(muted_label("RECENT FOLDERS", size=11))
            for path in recent:
                name = path.rstrip("\\/").split("\\")[-1].split("/")[-1] or path
                self.body.add_widget(
                    flat_button(name, "sidebar", size_hint_y=None,
                                height=dp(46),
                                on_release=lambda *_, p=path: self.navigate(p)))

        self.body.add_widget(muted_label("FOLDERS", size=11))
        parent = flow.parent_folder(self.current)
        if parent is not None:
            self.body.add_widget(
                flat_button(".. (up)", "sidebar", on_release=self._go_up,
                            size_hint_y=None, height=dp(46)))

        subfolders = flow.list_subfolders(self.current)
        for name, path in subfolders:
            self.body.add_widget(
                flat_button(name, "card", size_hint_y=None,
                            height=dp(48),
                            on_release=lambda *_, p=path: self.navigate(p)))

        if not subfolders:
            self.body.add_widget(
                muted_label("No subfolders here — use “Open this folder”."))


def _is_dir(path) -> bool:
    try:
        import os

        return os.path.isdir(path)
    except OSError:
        return False


class FileRowWidget(BoxLayout):
    """One media file row: selection toggle, media tile, dates, mismatch chip.

    The media tile is a plain kind badge (IMG / VID / FILE). The old
    AsyncImage thumbnails pointed Kivy at the original full-resolution
    photos, so opening a folder with many images decoded and uploaded
    dozens of multi-megapixel textures on the UI thread and triggered the
    "MD Studio isn't responding" ANR; text badges render instantly and
    use no image memory.
    """

    def __init__(self, row, files_screen):
        super().__init__(size_hint_y=None, height=dp(68), spacing=dp(8),
                         padding=(dp(8), dp(6)))
        self.row = row
        self.files_screen = files_screen

        self.select_btn = flat_button("[x]" if row.selected else "[ ]",
                                      "accent" if row.selected else "sidebar",
                                      text_color="on_accent" if row.selected else "text_muted",
                                      size_hint_x=None, width=dp(40),
                                      font_size=12,
                                      on_release=self._toggle)
        self.add_widget(self.select_btn)

        tile = BoxLayout(size_hint_x=None, width=dp(48))
        paint(tile, "sidebar")
        badge = Label(text=flow.media_badge(row.file_info.kind),
                      color=col("text_muted"), font_size=11, bold=True,
                      halign="center", valign="middle")
        tile.add_widget(badge)
        self.add_widget(tile)

        info = BoxLayout(orientation="vertical", spacing=dp(2))
        name = Label(text=row.file_info.name, color=col("text"), font_size=14,
                     halign="left", valign="middle", shorten=True)
        name.bind(size=name.setter("text_size"))
        info.add_widget(name)

        filesystem = row.file_info.file_modify_date.strftime("%Y-%m-%d %H:%M")
        embedded = row.embedded_date or "no embedded date"
        detail = Label(
            text=f"File: {filesystem}   ·   Embedded: {embedded}   ·   "
                 f"{flow.format_size(row.file_info.size_bytes)}",
            color=col("text_muted"), font_size=11,
            halign="left", valign="middle", shorten=True)
        detail.bind(size=detail.setter("text_size"))
        info.add_widget(detail)

        tap_target = Button(text="", background_normal="", background_down="",
                            background_color=(0, 0, 0, 0),
                            on_release=lambda *_: self.files_screen.open_detail(self.row))
        info.add_widget(tap_target)
        self.add_widget(info)

        self.chip = Label(text="", color=col("yellow"), font_size=12,
                          size_hint_x=None, width=dp(70), halign="center",
                          valign="middle")
        self.add_widget(self.chip)

        paint(self, "warn_bg" if row.mismatch else "card", border=True)
        self.refresh_chip()
        self.refresh_selection()

    def refresh_chip(self):
        if self.row.mismatch is True:
            self.chip.text = "mismatch"
            self.chip.color = col("yellow")
        elif self.row.mismatch is False:
            self.chip.text = "match"
            self.chip.color = col("green")
        else:
            self.chip.text = "no date"
            self.chip.color = col("text_muted")

    def refresh_selection(self):
        if self.row.selected:
            self.select_btn.text = "[x]"
            self.select_btn.background_color = col("accent")
            self.select_btn.color = col("on_accent")
        else:
            self.select_btn.text = "[ ]"
            self.select_btn.background_color = col("sidebar")
            self.select_btn.color = col("text_muted")

    def _toggle(self, *_):
        """Flip this row's selection and refresh the button + fix counter."""
        self.row.selected = not self.row.selected
        self.refresh_selection()
        self.files_screen._update_fix_label()


class FilesScreen(Screen):
    """The core flow: review a folder's media and batch-fix its timestamps."""

    def __init__(self, app):
        super().__init__(name="files")
        self.app = app
        self.path = None
        self.recursive = False
        self.rows: "list[flow.FileRow]" = []
        self.widgets: "list[tuple[flow.FileRow, FileRowWidget]]" = []
        self._load_generation = 0
        self._poll_event = None
        self._processor = None

        root = BoxLayout(orientation="vertical")
        paint(root, "bg")

        header = BoxLayout(size_hint_y=None, height=dp(48), spacing=dp(8),
                           padding=(dp(10), 0))
        self.back_btn = flat_button("Back", "card", font_size=11,
                                    on_release=self._back,
                                    size_hint_x=None, width=dp(56))
        self.path_label = muted_label(size=11)
        header.add_widget(self.back_btn)
        header.add_widget(self.path_label)
        header.add_widget(flat_button("Settings", "card", font_size=11,
                                      on_release=self._open_settings,
                                      size_hint_x=None, width=dp(76)))
        root.add_widget(header)

        search_row = BoxLayout(size_hint_y=None, height=dp(42), spacing=dp(8),
                               padding=(dp(10), 0))
        self.search = TextInput(hint_text="Search files…", multiline=False,
                                font_size=13, background_color=col("card"),
                                background_normal="", background_active="",
                                foreground_color=col("text"),
                                hint_text_color=col("text_muted"),
                                cursor_color=col("accent"),
                                padding=(dp(10), dp(8)))
        self.search.bind(text=lambda *_: self._apply_filter())
        search_row.add_widget(self.search)
        root.add_widget(search_row)

        chips = BoxLayout(size_hint_y=None, height=dp(38), spacing=dp(6),
                          padding=(dp(10), 0))
        self.filter_buttons = []
        for label, mode in (("All", "all"), ("Mismatched", "mismatched"),
                            ("Matched", "matched"), ("No dates", "nodate")):
            button = ToggleButton(text=label, group="mds_filter",
                                  font_size=11)
            # Plain attribute (not a Kivy property): bind() would register
            # an observer that never fires; _filter_mode reads it directly.
            button.mode = mode
            style_toggle(button)
            button.bind(state=lambda *_: self._apply_filter())
            chips.add_widget(button)
            self.filter_buttons.append(button)
        root.add_widget(chips)

        selects = BoxLayout(size_hint_y=None, height=dp(36), spacing=dp(6),
                            padding=(dp(10), 0))
        selects.add_widget(flat_button("Select all", "sidebar", font_size=11,
                                       on_release=self._select_all))
        selects.add_widget(flat_button("Select mismatches", "sidebar",
                                       font_size=11,
                                       on_release=self._select_mismatches))
        selects.add_widget(flat_button("Clear", "sidebar", font_size=11,
                                       on_release=self._select_clear))
        root.add_widget(selects)

        toggles = BoxLayout(size_hint_y=None, height=dp(40), spacing=dp(6),
                            padding=(dp(10), 0))
        self.recursive_btn = ToggleButton(text="Subfolders", font_size=11)
        style_toggle(self.recursive_btn)
        self.recursive_btn.bind(state=lambda *_: self._toggle_recursive())
        toggles.add_widget(self.recursive_btn)
        # Source toggle: filesystem modify date (off, the historical
        # behaviour) vs filesystem create date (on). The job captures the
        # choice at start, so mid-batch flips only affect the next batch.
        self.source_btn = ToggleButton(
            text="Modify date", font_size=11,
            **{"background_color": col("card")})
        style_toggle(self.source_btn,
                     label_fn=lambda state: ("Source: Create date"
                                             if state == "down"
                                             else "Source: Modify date"))
        toggles.add_widget(self.source_btn)
        self.backup_btn = ToggleButton(text="Backup", font_size=11)
        style_toggle(self.backup_btn)
        toggles.add_widget(self.backup_btn)
        root.add_widget(toggles)

        scroll = ScrollView()
        self.list_box = BoxLayout(orientation="vertical", size_hint_y=None,
                                  spacing=dp(6), padding=(dp(10), dp(4)))
        self.list_box.bind(minimum_height=self.list_box.setter("height"))
        scroll.add_widget(self.list_box)
        self.empty_label = muted_label("No media files found in this folder.")
        self.list_box.add_widget(self.empty_label)
        root.add_widget(scroll)

        footer = BoxLayout(orientation="vertical", size_hint_y=None,
                           height=dp(140), padding=(dp(10), dp(6)),
                           spacing=dp(4))
        self.status_label = muted_label(size=12)
        footer.add_widget(self.status_label)
        self.progress = ProgressBar(max=1, value=0, size_hint_y=None,
                                    height=dp(6))
        self.progress.opacity = 0
        footer.add_widget(self.progress)

        actions = BoxLayout(size_hint_y=None, height=dp(50), spacing=dp(8))
        self.restore_btn = flat_button("Restore backups", "card",
                                       font_size=12, on_release=self._restore,
                                       size_hint_x=1.1)
        self.fix_btn = flat_button("Fix timestamps", "accent",
                                   text_color="on_accent", on_release=self._fix)
        self.cancel_btn = flat_button("Cancel", "card", on_release=self._cancel)
        self.cancel_btn.opacity = 0
        self.cancel_btn.disabled = True
        actions.add_widget(self.restore_btn)
        actions.add_widget(self.fix_btn)
        actions.add_widget(self.cancel_btn)
        footer.add_widget(actions)
        root.add_widget(footer)

        self.add_widget(root)

        settings = self.app.settings
        self.recursive = settings.get("recursive_scan", False)
        self.recursive_btn.state = "down" if self.recursive else "normal"
        backup_on = settings.get("backup_before_write", True)
        self.backup_btn.state = "down" if backup_on else "normal"
        # Set the default filter LAST: flipping it fires _apply_filter,
        # which needs the list box and footer buttons built above.
        self.filter_buttons[0].state = "down"

    # --- navigation ---------------------------------------------------------

    def _back(self, *_):
        self.app.goto("picker")

    def _open_settings(self, *_):
        self.app.goto("settings")

    def _toggle_recursive(self):
        self.recursive = self.recursive_btn.state == "down"
        save_settings({"recursive_scan": self.recursive})
        if self.path is not None:
            self.load(self.path)

    def _source_tag(self) -> str:
        """The source the next batch copies from, per the source toggle."""
        return (FILE_CREATE_SOURCE if self.source_btn.state == "down"
                else FILE_MODIFY_SOURCE)

    def _filter_mode(self) -> str:
        for button in self.filter_buttons:
            if button.state == "down":
                return getattr(button, "mode", "all")
        return "all"

    # --- folder loading (worker thread -> clock) ------------------------------

    def load(self, path):
        """Scan `path` on a worker thread; stale results are dropped."""
        self.path = path
        self.path_label.text = path
        self.status_label.text = "Scanning…"
        self.list_box.clear_widgets()
        self.rows = []
        self.widgets = []
        self._load_generation += 1
        generation = self._load_generation
        threading.Thread(target=self._load_worker,
                         args=(generation, path, self.recursive),
                         daemon=True).start()

    def _load_worker(self, generation, path, recursive):
        rows = flow.load_folder(path, recursive=recursive,
                                engine=self.app.engine)
        Clock.schedule_once(lambda _dt: self._apply_load(generation, rows), 0)

    def _apply_load(self, generation, rows):
        if generation != self._load_generation:
            return  # a newer scan superseded this one
        self.rows = rows
        self._apply_filter()

    def _apply_filter(self):
        """Rebuild the visible list from the rows + current search/filter."""
        visible = flow.filter_rows(self.rows, self.search.text,
                                   self._filter_mode())
        self.list_box.clear_widgets()
        self.widgets = []
        if not visible:
            self.list_box.add_widget(self.empty_label)
            self._update_fix_label()
            return
        for row in visible:
            widget = FileRowWidget(row, self)
            self.list_box.add_widget(widget)
            self.widgets.append((row, widget))
        self._update_fix_label()

    def _update_fix_label(self):
        selected = sum(1 for row in self.rows if row.selected)
        if not self.rows:
            self.status_label.text = "No media files found."
            self.fix_btn.text = "Fix timestamps"
            self.fix_btn.disabled = not self.rows
            return
        self.fix_btn.text = f"Fix ({selected})"
        self.fix_btn.disabled = selected == 0
        mismatches = sum(1 for row in self.rows if row.mismatch)
        visible = len(self.widgets)
        if visible == len(self.rows):
            self.status_label.text = (
                f"{len(self.rows)} file(s) — {mismatches} mismatched"
            )
        else:
            self.status_label.text = (
                f"Showing {visible} of {len(self.rows)} — "
                f"{mismatches} mismatched"
            )

    # --- selection shortcuts ---------------------------------------------------

    def _select_all(self, *_):
        visible = {id(row) for row in self._visible_rows()}
        for row in self.rows:
            row.selected = id(row) in visible
        self._refresh_widgets()

    def _select_mismatches(self, *_):
        visible = {id(row) for row in self._visible_rows()}
        for row in self.rows:
            row.selected = id(row) in visible and row.mismatch is True
        self._refresh_widgets()

    def _select_clear(self, *_):
        for row in self.rows:
            row.selected = False
        self._refresh_widgets()

    def _visible_rows(self):
        return [row for row, _w in self.widgets]

    def _refresh_widgets(self):
        for _row, widget in self.widgets:
            widget.refresh_selection()
        self._update_fix_label()

    # --- file detail popup ------------------------------------------------------

    def open_detail(self, row):
        info = row.file_info
        rows = [
            ("Filesystem modified",
             info.file_modify_date.strftime("%Y-%m-%d %H:%M:%S"), "text"),
            ("Filesystem created",
             info.file_create_date.strftime("%Y-%m-%d %H:%M:%S"), "text"),
        ]
        for name in TIMESTAMP_FIELDS:
            entry = row.comparison.get(name) or {}
            value = entry.get("value")
            if not value:
                continue
            matches = entry.get("matches_file_modified")
            color_key = "green" if matches else "red" if matches is False else "text"
            rows.append((f"Embedded {name}", value, color_key))

        content = BoxLayout(orientation="vertical", spacing=dp(10),
                            padding=(dp(12), dp(10)))
        paint(content, "card")
        content.add_widget(label_line(info.name, size=15))
        content.add_widget(muted_label(
            f"{config.kind_for_extension(info.extension).title()} · "
            f"{flow.format_size(info.size_bytes)}", size=12))
        scroll = ScrollView()
        scroll.add_widget(info_block(rows))
        content.add_widget(scroll)
        close_btn = flat_button("Close", "accent", text_color="on_accent",
                                size_hint_y=None, height=dp(46))
        popup = make_popup("File details", content)
        close_btn.bind(on_release=lambda *_: popup.dismiss())
        content.add_widget(close_btn)
        popup.open()

    # --- batch execution ------------------------------------------------------

    def _fix(self, *_):
        selected_files = [row.file_info for row in self.rows if row.selected]
        if not selected_files:
            return

        job = BatchJob(files=selected_files,
                       source_tag=self._source_tag(),
                       destinations=list(TIMESTAMP_FIELDS))
        events: "queue.Queue" = queue.Queue()
        self._processor = BatchProcessor(
            engine=self.app.engine,
            job=job,
            events=events,
            backup=self.backup_btn.state == "down",
        )
        self._set_controls_enabled(False)
        self.progress.value = 0
        self.progress.opacity = 1
        self.status_label.text = "Starting…"

        threading.Thread(target=self._processor.run, daemon=True).start()
        self._poll_event = Clock.schedule_interval(
            lambda dt: self._drain_events(events), 0.2)

    def _cancel(self, *_):
        if self._processor is not None:
            self._processor.cancel()
            self.status_label.text = "Cancelling after current file…"

    def _drain_events(self, events):
        try:
            event = events.get_nowait()
        except queue.Empty:
            # Gaps between events are normal (large files take seconds);
            # keep polling until the "finished" event arrives.
            return True

        kind = event.get("kind")
        if kind == "start":
            total = max(1, event.get("total", 0))
            self.progress.max = total
            self.progress.value = 0
            self.status_label.text = f"Processing 0/{total}…"
        elif kind == "current":
            name = event.get("name", "")
            self.status_label.text = f"Processing {event.get('index', 0) + 1}: {name}"
        elif kind == "file":
            result = event.get("result")
            if result is not None:
                self.progress.value += 1
                self.status_label.text = (
                    f"{result.name}: {result.status} — {result.message}"
                )
        elif kind == "finished":
            summary = event.get("summary", {})
            counts = summary.get("counts", {})
            word = "cancelled" if summary.get("cancelled") else "finished"
            self.status_label.text = (
                f"{word}: {counts.get('completed', 0)} fixed, "
                f"{counts.get('skipped', 0)} skipped, "
                f"{counts.get('failed', 0)} failed "
                f"({summary.get('elapsed', 0)}s)"
            )
            app_logger.record_result(summary)
            self._finish_batch()
            return False  # stop the Clock interval

        return True  # keep polling

    def _set_controls_enabled(self, enabled: bool):
        self.fix_btn.disabled = not enabled
        self.back_btn.disabled = not enabled
        self.recursive_btn.disabled = not enabled
        self.restore_btn.disabled = not enabled
        self.search.disabled = not enabled
        self.cancel_btn.disabled = enabled
        self.cancel_btn.opacity = 1 if enabled else 0

    def _finish_batch(self):
        self._processor = None
        self._poll_event = None
        self.progress.opacity = 0
        self._set_controls_enabled(True)
        # Let gallery apps see the new dates straight away.
        media_rescan([row.file_info.path for row in self.rows if row.selected])
        # Refresh embedded dates so the list reflects what was written.
        if self.path is not None:
            self.load(self.path)

    # --- restore backups ------------------------------------------------------

    def _restore(self, *_):
        """Scan the open folder for .bak siblings and offer the restore."""
        if self.path is None:
            return
        directories = flow.backup_directories(self.path,
                                              recursive=self.recursive)
        pairs = find_backups(directories)
        if not pairs:
            self.status_label.text = "No backups found in this folder."
            return
        sample = pairs[0][0].name
        self._ask_restore(pairs, sample)

    def _ask_restore(self, pairs, sample):
        content = BoxLayout(orientation="vertical", spacing=dp(12),
                            padding=(dp(14), dp(12)))
        paint(content, "card")
        content.add_widget(label_line(
            f"{len(pairs)} backup file(s) found"
            f" (e.g. {sample}.bak).", size=15))
        content.add_widget(label_line(
            "Each .bak will be copied back over its original. "
            "The backups stay in place unless you delete them afterwards.",
            color_key="text_muted", size=13))
        buttons = BoxLayout(size_hint_y=None, height=dp(48), spacing=dp(8))
        popup = make_popup("Restore backups", content, size_hint=(0.92, 0.45))
        cancel_btn = flat_button("Cancel", "sidebar", on_release=lambda *_: popup.dismiss())
        confirm_btn = flat_button("Restore", "accent", text_color="on_accent",
                                  on_release=lambda *_: (popup.dismiss(),
                                                         self._run_restore(pairs)))
        buttons.add_widget(cancel_btn)
        buttons.add_widget(confirm_btn)
        content.add_widget(buttons)
        popup.open()

    def _run_restore(self, pairs):
        self._set_controls_enabled(False)
        self.status_label.text = f"Restoring {len(pairs)} backup(s)…"

        def worker():
            result = restore_backups(pairs)
            Clock.schedule_once(lambda _dt: self._restore_done(result, pairs), 0)

        threading.Thread(target=worker, daemon=True).start()

    def _restore_done(self, result, pairs):
        self._set_controls_enabled(True)
        self.status_label.text = (
            f"Restored {result['restored']}, recreated {result['recreated']}, "
            f"failed {result['failed']}"
        )
        app_logger.record_result({
            "source_tag": "Restore .bak backups",
            "destinations": [],
            "total": len(pairs),
            "counts": {"completed": result["restored"] + result["recreated"],
                       "skipped": 0, "failed": result["failed"]},
            "elapsed": 0,
            "cancelled": False,
        })
        if result["failed"]:
            return
        # Same one-question flow as the desktop: backups are kept by
        # default; deleting is the explicit opt-in.
        self._ask_delete_backups(pairs)

    def _ask_delete_backups(self, pairs):
        content = BoxLayout(orientation="vertical", spacing=dp(12),
                            padding=(dp(14), dp(12)))
        paint(content, "card")
        content.add_widget(label_line("Restore complete.", size=15))
        content.add_widget(label_line(
            "Delete the .bak files now? Keeping them lets you restore "
            "again later.", color_key="text_muted", size=13))
        buttons = BoxLayout(size_hint_y=None, height=dp(48), spacing=dp(8))
        popup = make_popup("Backups", content, size_hint=(0.92, 0.42))

        def keep(*_):
            popup.dismiss()
            media_rescan([str(original) for original, _bak in pairs])
            if self.path is not None:
                self.load(self.path)

        def delete(*_):
            popup.dismiss()
            removed = 0
            for _original, backup in pairs:
                try:
                    backup.unlink()
                    removed += 1
                except OSError:
                    continue
            self.status_label.text = f"Deleted {removed} backup file(s)."
            media_rescan([str(original) for original, _bak in pairs])
            if self.path is not None:
                self.load(self.path)

        buttons.add_widget(flat_button("Keep backups", "accent",
                                       text_color="on_accent", on_release=keep))
        buttons.add_widget(flat_button("Delete them", "card",
                                       on_release=delete))
        content.add_widget(buttons)
        popup.open()


class SettingsScreen(Screen):
    """Theme, scan defaults, backup default, and engine information."""

    def __init__(self, app):
        super().__init__(name="settings")
        self.app = app

        root = BoxLayout(orientation="vertical")
        paint(root, "bg")

        header = BoxLayout(size_hint_y=None, height=dp(48), spacing=dp(8),
                           padding=(dp(10), 0))
        header.add_widget(flat_button("Back", "card", font_size=11,
                                      on_release=self._back,
                                      size_hint_x=None, width=dp(56)))
        header.add_widget(Label(text="Settings", font_size=18, color=col("text"),
                                halign="left", valign="middle"))
        root.add_widget(header)

        scroll = ScrollView()
        body = BoxLayout(orientation="vertical", size_hint_y=None,
                         spacing=dp(16), padding=(dp(14), dp(10)))
        body.bind(minimum_height=body.setter("height"))

        body.add_widget(self._section("APPEARANCE"))
        theme_row = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(8))
        theme_row.add_widget(muted_label("Theme", size=13))
        appearance = self.app.settings.get("appearance", "dark")
        self.theme_btn = ToggleButton(
            text="Light" if appearance == "dark" else "Dark",
            font_size=12, size_hint_x=None, width=dp(110))
        style_toggle(self.theme_btn)
        self.theme_btn.bind(state=lambda *_: self._toggle_theme())
        theme_row.add_widget(self.theme_btn)
        body.add_widget(theme_row)

        body.add_widget(self._section("SCANNING & BACKUP"))
        recursive_row = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(8))
        recursive_row.add_widget(muted_label("Include subfolders by default",
                                             size=13))
        self.recursive_default = ToggleButton(font_size=12, size_hint_x=None,
                                              width=dp(110))
        style_toggle(self.recursive_default,
                     label_fn=lambda state: "On" if state == "down" else "Off")
        self.recursive_default.state = (
            "down" if self.app.settings.get("recursive_scan", False) else "normal")
        self.recursive_default.bind(
            state=lambda *_: self._persist("recursive_scan",
                                           self.recursive_default.state == "down"))
        recursive_row.add_widget(self.recursive_default)
        body.add_widget(recursive_row)

        backup_row = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(8))
        backup_row.add_widget(muted_label("Back up files before writing",
                                          size=13))
        self.backup_default = ToggleButton(font_size=12, size_hint_x=None,
                                           width=dp(110))
        style_toggle(self.backup_default,
                     label_fn=lambda state: "On" if state == "down" else "Off")
        self.backup_default.state = (
            "down" if self.app.settings.get("backup_before_write", True) else "normal")
        self.backup_default.bind(
            state=lambda *_: self._persist("backup_before_write",
                                           self.backup_default.state == "down"))
        backup_row.add_widget(self.backup_default)
        body.add_widget(backup_row)

        body.add_widget(self._section("METADATA ENGINE"))
        engine = self.app.engine
        engine_row = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(8))
        engine_row.add_widget(muted_label(
            f"Active: {ENGINE_LABELS.get(engine.name, engine.name)}", size=13))
        others = [name for name in ("exiftool", "python") if name != engine.name]
        if others:
            other = others[0]
            try:
                candidate = create_engine(other)
                available = candidate.is_available()
            except Exception:
                available = False
            if available:
                switch = flat_button(
                    f"Use {ENGINE_LABELS[other]}", "card", font_size=12,
                    on_release=lambda *_, n=other: self._switch_engine(n))
                engine_row.add_widget(switch)
        body.add_widget(engine_row)
        engine_note = muted_label(
            "ExifTool needs its Perl runtime; the built-in engine covers "
            "JPEG, PNG, HEIC, MP4 and MOV without external binaries.",
            size=11)
        body.add_widget(engine_note)

        body.add_widget(self._section("HISTORY"))
        body.add_widget(muted_label(
            "Review finished timestamp batches and backup restores stored "
            "on this device.", size=12))
        body.add_widget(flat_button("Open history", "card", font_size=13,
                                    on_release=self._open_history,
                                    size_hint_y=None, height=dp(44)))

        body.add_widget(self._section("ABOUT"))
        body.add_widget(muted_label(
            f"{config.APP_NAME} fixes the dates Google Photos shows by "
            "writing filesystem dates into your media's embedded date tags.",
            size=12))
        body.add_widget(muted_label(
            "Fixes are backed up as .bak siblings first (see Backup above) "
            "and can be restored from any folder list.",
            size=12))

        scroll.add_widget(body)
        root.add_widget(scroll)
        self.add_widget(root)

    def _section(self, title: str) -> Label:
        return muted_label(title.upper(), size=11)

    def _back(self, *_):
        self.app.goto(self.app.return_screen)

    def _open_history(self, *_):
        self.app.goto("history")

    def _toggle_theme(self):
        # The button text names the theme it will switch TO ("Light" when
        # currently dark, "Dark" when currently light), so read the target
        # from the text rather than the toggle state.
        name = "light" if self.theme_btn.text.strip() == "Light" else "dark"
        self.app.settings["appearance"] = name
        save_settings({"appearance": name})
        self.app.rebuild_ui()

    def _persist(self, key: str, value):
        self.app.settings[key] = value
        save_settings({key: value})

    def _switch_engine(self, name):
        self.app.settings["metadata_engine"] = name
        save_settings({"metadata_engine": name})
        self.app.rebuild_ui()


class HistoryScreen(Screen):
    """Review finished batch and restore jobs (desktop History page parity).

    Reads the same persistent history store the app records to
    (utils.logger: logs/history.json), newest first. Reachable from the
    folder picker's header and from Settings; the list reloads every time
    the screen becomes current so a just-finished batch shows immediately.
    Clear asks for confirmation, then empties the store on disk.
    """

    def __init__(self, app):
        super().__init__(name="history")
        self.app = app

        root = BoxLayout(orientation="vertical")
        paint(root, "bg")

        header = BoxLayout(size_hint_y=None, height=dp(48), spacing=dp(8),
                           padding=(dp(10), 0))
        header.add_widget(flat_button("Back", "card", font_size=11,
                                      on_release=self._back,
                                      size_hint_x=None, width=dp(56)))
        header.add_widget(Label(text="History", font_size=18, color=col("text"),
                                halign="left", valign="middle"))
        root.add_widget(header)

        toolbar = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(8),
                            padding=(dp(10), 0))
        self.count_label = muted_label(size=12)
        toolbar.add_widget(self.count_label)
        toolbar.add_widget(flat_button("Refresh", "card", font_size=12,
                                       on_release=lambda *_: self.refresh(),
                                       size_hint_x=None, width=dp(84)))
        self.clear_btn = flat_button("Clear", "card", font_size=12,
                                     text_color="red",
                                     on_release=self._confirm_clear,
                                     size_hint_x=None, width=dp(72))
        toolbar.add_widget(self.clear_btn)
        root.add_widget(toolbar)

        scroll = ScrollView()
        self.list_box = BoxLayout(orientation="vertical", size_hint_y=None,
                                  spacing=dp(8), padding=(dp(10), dp(4)))
        self.list_box.bind(minimum_height=self.list_box.setter("height"))
        scroll.add_widget(self.list_box)
        root.add_widget(scroll)

        self.add_widget(root)
        self.refresh()

    def on_enter(self):
        """Reload whenever the screen becomes current (returns from files)."""
        self.refresh()

    def _back(self, *_):
        self.app.sm.current = self.app.history_return

    def refresh(self):
        """Rebuild the job list from the persistent history store."""
        jobs = app_logger.get_processing_history()
        self.count_label.text = f"{len(jobs)} job(s) recorded"
        self.clear_btn.disabled = not jobs
        self.list_box.clear_widgets()
        if not jobs:
            self.list_box.add_widget(muted_label(
                "No processing jobs recorded yet. Run a batch or restore "
                "backups to build history.", size=12))
            return
        for job in jobs:
            self.list_box.add_widget(self._job_card(job))

    def _job_card(self, job):
        display = flow.history_job_display(job)
        lines = [
            (display["title"], "yellow" if display["cancelled"] else "text",
             13),
            (display["route"], "text_muted", 12),
            (display["totals"], "text_muted", 12),
        ]
        if display["files"]:
            lines.append((display["files"], "text_muted", 11))

        card = BoxLayout(orientation="vertical", size_hint_y=None,
                         spacing=dp(2), padding=(dp(10), dp(8)))
        card.bind(minimum_height=card.setter("height"))
        for text, color_key, size in lines:
            if color_key == "text_muted":
                label = muted_label(text, size=size)
            else:
                label = label_line(text, color_key=color_key, size=size)
            label.size_hint_y = None
            label.height = dp(22)
            card.add_widget(label)
        paint(card, "card", border=True)
        return card

    def _confirm_clear(self, *_):
        if not app_logger.get_processing_history():
            return
        content = BoxLayout(orientation="vertical", spacing=dp(12),
                            padding=(dp(14), dp(12)))
        paint(content, "card")
        content.add_widget(label_line("Clear all recorded jobs?", size=15))
        content.add_widget(label_line(
            "Stored job records on this device are removed. Media files "
            "and backups are not touched.",
            color_key="text_muted", size=13))
        buttons = BoxLayout(size_hint_y=None, height=dp(48), spacing=dp(8))
        popup = make_popup("Clear history", content, size_hint=(0.92, 0.46))
        buttons.add_widget(flat_button("Cancel", "sidebar",
                                       on_release=lambda *_: popup.dismiss()))
        buttons.add_widget(flat_button("Clear all", "accent",
                                       text_color="on_accent",
                                       on_release=lambda *_: (popup.dismiss(),
                                                              self._clear())))
        content.add_widget(buttons)
        popup.open()

    def _clear(self):
        app_logger.clear_history()
        self.refresh()


# --- application ------------------------------------------------------------------


class MDStudioApp(App):
    title = config.APP_NAME

    def build(self):
        self._load_settings_and_engine()
        self.return_screen = "picker"
        self.history_return = "picker"

        manager = ScreenManager()
        self._populate_screens(manager)
        self.sm = manager

        if IS_ANDROID and not all_files_access_granted():
            manager.current = "permission"
        else:
            manager.current = "picker"
        return manager

    def _load_settings_and_engine(self):
        self.settings = load_settings()
        config.apply_theme(self.settings.get("appearance", "dark"))
        engine = create_engine(self.settings.get("metadata_engine"))
        if IS_ANDROID and not engine.is_available():
            # A stale ExifTool preference on a phone: fall back to built-in.
            engine = create_engine("python")
        self.engine = engine

    def _populate_screens(self, manager):
        manager.add_widget(PermissionScreen(self))
        manager.add_widget(FolderPickerScreen(self))
        manager.add_widget(FilesScreen(self))
        manager.add_widget(SettingsScreen(self))
        manager.add_widget(HistoryScreen(self))

    def rebuild_ui(self):
        """Rebuild every screen after a theme or engine change.

        Screens paint their colours at build time, so a theme flip means
        new widgets. The current screen and the open folder are preserved;
        the file list is re-scanned so rows pick up the new palette.
        """
        self._load_settings_and_engine()
        current = self.sm.current
        self.sm.clear_widgets()
        self._populate_screens(self.sm)
        self.sm.current = current
        if current == "files":
            files = self.sm.get_screen("files")
            if files.path is not None:
                files.load(files.path)

    def goto(self, name: str):
        """Switch screens, remembering where Settings/History return to."""
        if name == "settings":
            self.return_screen = self.sm.current
        elif name == "history" and self.sm.current != "history":
            self.history_return = self.sm.current
        self.sm.current = name

    def open_folder(self, path):
        """Hand a folder to the Files screen and navigate there."""
        recent = flow.remember_folder(self.settings.get("recent_folders", []),
                                      path)
        self.settings["recent_folders"] = recent
        save_settings({"recent_folders": recent})
        self.goto("files")
        self.sm.get_screen("files").load(path)

    def on_android_back(self):
        """Hardware/gesture Back: Files/Settings -> picker, History -> origin."""
        if self.sm.current in ("files", "settings"):
            self.sm.current = "picker"
            return True
        if self.sm.current == "history":
            target = self.history_return
            self.sm.current = (
                target if target in ("picker", "files", "settings") else "picker")
            return True
        return False


def run_android():
    """Entry point called from main() inside the APK."""
    from utils.logger import setup_logging
    from utils.telemetry import flush, init_telemetry

    setup_logging()
    init_telemetry("android")
    try:
        MDStudioApp().run()
    except BaseException:
        # Make sure a fatal startup/run exception reaches Sentry before the
        # interpreter (and with it the process on Android) goes away.
        flush(timeout=3.0)
        raise