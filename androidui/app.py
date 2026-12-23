"""MD Studio for Android — Kivy port of the core flow (Phase F).

Single-purpose mobile app, deliberately narrower than the desktop build:
grant all-files access, pick a folder, review its media files with filesystem
vs embedded dates, and batch-fix timestamps from the filesystem date. Every
decision is delegated to androidui.flow and the shared core/ logic; this
module only draws widgets and moves work between threads.

Scanning and metadata reads run on worker threads and land on the UI thread
through Clock.schedule_once (Kivy's clock dispatch is thread-safe); batch
execution reuses core.processor.BatchProcessor with its events queue, polled
by a Clock interval so the progress UI never blocks.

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
from kivy.uix.label import Label
from kivy.uix.scrollview import ScrollView
from kivy.uix.screenmanager import Screen, ScreenManager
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
)
from utils.settings import load_settings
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


def paint(widget, color_key: str) -> None:
    """Fill a widget's background with a live palette colour.

    BoxLayout and friends draw nothing without a background *image*, so
    background_color alone would be invisible; a canvas.before Color +
    Rectangle is the reliable way, kept in sync on move/resize.
    """
    from kivy.graphics import Color, Rectangle

    rect = Rectangle(pos=widget.pos, size=widget.size)
    widget.canvas.before.add(Color(*col(color_key)))
    widget.canvas.before.add(rect)

    def _sync(_instance, _value=None):
        rect.pos = widget.pos
        rect.size = widget.size

    widget.bind(pos=_sync, size=_sync)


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


# --- screens ---------------------------------------------------------------------


class PermissionScreen(Screen):
    """Gate shown until All-files access is granted (Android 11+)."""

    def __init__(self, app):
        super().__init__(name="permission")
        self.app = app

        root = BoxLayout(orientation="vertical", padding=dp(24), spacing=dp(16))
        root.add_widget(Label(text=config.APP_NAME, font_size=28,
                              color=col("accent"), size_hint_y=None,
                              height=dp(40)))
        root.add_widget(Label(
            text="MD Studio reads your media from shared storage.\n\n"
                 "On Android 11 and newer it needs “All files access”.\n"
                 "Tap below, enable the toggle for MD Studio, then come "
                 "back and continue.",
            color=col("text"), font_size=15, halign="left",
            valign="middle", text_size=(dp(320), None)))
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
            self.app.sm.current = "picker"


class FolderPickerScreen(Screen):
    """In-app folder navigation over shared storage.

    A native folder-picker dialog would need the SAF integration; with All
    files access the plain os-level navigation in androidui.flow is enough
    for the core flow, and it keeps pathlib working everywhere.
    """

    def __init__(self, app):
        super().__init__(name="picker")
        self.app = app
        self.current = storage_root()

        root = BoxLayout(orientation="vertical", padding=(dp(12), dp(8)),
                         spacing=dp(8))
        header = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(8))
        self.back_btn = flat_button("←", "card",
                                    on_release=self._go_up, size_hint_x=None,
                                    width=dp(44))
        self.path_label = muted_label(size=12)
        header.add_widget(self.back_btn)
        header.add_widget(self.path_label)
        root.add_widget(header)

        scroll = ScrollView()
        self.folder_box = BoxLayout(orientation="vertical", size_hint_y=None,
                                    spacing=dp(6))
        self.folder_box.bind(minimum_height=self.folder_box.setter("height"))
        scroll.add_widget(self.folder_box)
        root.add_widget(scroll)

        self.open_btn = flat_button("Open this folder", "accent",
                                    text_color="on_accent",
                                    on_release=self._open,
                                    size_hint_y=None, height=dp(56))
        root.add_widget(self.open_btn)
        self.add_widget(root)
        self.populate()

    # --- navigation ---------------------------------------------------------

    def on_enter(self):
        """Refresh whenever the screen becomes current (returning from Files)."""
        self.populate()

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
        self.folder_box.clear_widgets()

        parent = flow.parent_folder(self.current)
        if parent is not None:
            self.folder_box.add_widget(
                flat_button(".. (up)", "sidebar", on_release=self._go_up,
                            height=dp(46), size_hint_y=None))

        subfolders = flow.list_subfolders(self.current)
        for name, path in subfolders:
            self.folder_box.add_widget(
                flat_button("📁 " + name, "card", size_hint_y=None,
                            height=dp(46),
                            on_release=lambda *_, p=path: self.navigate(p)))

        if not subfolders:
            self.folder_box.add_widget(
                muted_label("No subfolders here — use “Open this folder”."))


class FileRowWidget(BoxLayout):
    """One media file row: selection toggle, name, filesystem vs embedded date."""

    def __init__(self, row, files_screen):
        super().__init__(size_hint_y=None, height=dp(64), spacing=dp(8),
                         padding=(dp(8), dp(4)))
        self.row = row
        self.files_screen = files_screen

        self.select_btn = flat_button("☑", "accent" if row.selected else "sidebar",
                                      text_color="on_accent" if row.selected else "text_muted",
                                      size_hint_x=None, width=dp(44),
                                      on_release=self._toggle)
        self.add_widget(self.select_btn)

        info = BoxLayout(orientation="vertical", spacing=dp(2))
        name = Label(text=row.file_info.name, color=col("text"), font_size=14,
                     halign="left", valign="middle", shorten=True)
        name.bind(size=name.setter("text_size"))
        info.add_widget(name)

        filesystem = row.file_info.file_modify_date.strftime("%Y-%m-%d %H:%M")
        embedded = row.embedded_date or "—"
        detail = Label(text=f"Filesystem: {filesystem}    Embedded: {embedded}",
                       color=col("text_muted"), font_size=11,
                       halign="left", valign="middle", shorten=True)
        detail.bind(size=detail.setter("text_size"))
        info.add_widget(detail)
        self.add_widget(info)

        if row.mismatch:
            badge = Label(text="⚠", color=col("yellow"), font_size=18,
                          size_hint_x=None, width=dp(28))
            self.add_widget(badge)
            paint(self, "warn_bg")
        else:
            paint(self, "card")

    def _toggle(self, *_):
        """Flip this row's selection and refresh the button + fix counter."""
        self.row.selected = not self.row.selected
        if self.row.selected:
            self.select_btn.text = "☑"
            self.select_btn.background_color = col("accent")
            self.select_btn.color = col("on_accent")
        else:
            self.select_btn.text = "☐"
            self.select_btn.background_color = col("sidebar")
            self.select_btn.color = col("text_muted")
        self.files_screen._update_fix_label()


class FilesScreen(Screen):
    """The core flow: review a folder's media and batch-fix its timestamps."""

    def __init__(self, app):
        super().__init__(name="files")
        self.app = app
        self.path = None
        self.recursive = False
        self.rows: "list[flow.FileRow]" = []
        self._load_generation = 0
        self._poll_event = None
        self._processor = None

        root = BoxLayout(orientation="vertical")

        header = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(8),
                           padding=(dp(12), 0))
        self.back_btn = flat_button("← Folders", "card", on_release=self._back,
                                    size_hint_x=None, width=dp(96))
        self.path_label = muted_label(size=11)
        header.add_widget(self.back_btn)
        header.add_widget(self.path_label)
        root.add_widget(header)

        body = BoxLayout(orientation="vertical", padding=(dp(8), 0))
        toggles = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(8))
        self.recursive_btn = ToggleButton(text="Subfolders: off",
                                          background_normal="",
                                          background_down="", size_hint_y=None)
        self.recursive_btn.bind(state=lambda *_: self._toggle_recursive())
        toggles.add_widget(self.recursive_btn)
        # Source toggle: filesystem modify date (off, the historical
        # behaviour) vs filesystem create date (on). The job captures the
        # choice at start, so mid-batch flips only affect the next batch.
        self.source_btn = ToggleButton(text="Source: Modify date",
                                       background_normal="",
                                       background_down="", size_hint_y=None)
        self.source_btn.bind(state=lambda *_: self._update_source_label())
        toggles.add_widget(self.source_btn)
        self.backup_btn = ToggleButton(text="Backup: on", state="down",
                                       background_normal="",
                                       background_down="", size_hint_y=None)
        toggles.add_widget(self.backup_btn)
        body.add_widget(toggles)

        scroll = ScrollView()
        self.list_box = BoxLayout(orientation="vertical", size_hint_y=None,
                                  spacing=dp(6))
        self.list_box.bind(minimum_height=self.list_box.setter("height"))
        scroll.add_widget(self.list_box)
        self.empty_label = muted_label("No media files found in this folder.")
        self.list_box.add_widget(self.empty_label)
        body.add_widget(scroll)
        root.add_widget(body)

        footer = BoxLayout(orientation="vertical", size_hint_y=None,
                           height=dp(130), padding=(dp(12), dp(6)),
                           spacing=dp(6))
        self.engine_label = muted_label(size=11)
        footer.add_widget(self.engine_label)
        self.status_label = muted_label(size=12)
        footer.add_widget(self.status_label)

        actions = BoxLayout(size_hint_y=None, height=dp(52), spacing=dp(8))
        self.fix_btn = flat_button("Fix timestamps", "accent",
                                   text_color="on_accent", on_release=self._fix)
        self.cancel_btn = flat_button("Cancel", "card", on_release=self._cancel)
        self.cancel_btn.opacity = 0
        self.cancel_btn.disabled = True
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
        # Show the engine that was actually selected (the app may have
        # fallen back from a stale ExifTool preference on Android).
        engine = self.app.engine
        self.engine_label.text = f"Engine: {ENGINE_LABELS.get(engine.name, engine.name)}"

    # --- navigation ---------------------------------------------------------

    def _back(self, *_):
        self.app.sm.current = "picker"

    def _toggle_recursive(self):
        self.recursive = self.recursive_btn.state == "down"
        if self.path is not None:
            self.load(self.path)

    def _source_tag(self) -> str:
        """The source the next batch copies from, per the source toggle."""
        return (FILE_CREATE_SOURCE if self.source_btn.state == "down"
                else FILE_MODIFY_SOURCE)

    def _update_source_label(self, *_):
        self.source_btn.text = ("Source: Create date"
                                if self.source_btn.state == "down"
                                else "Source: Modify date")

    # --- folder loading (worker thread -> clock) ------------------------------

    def load(self, path):
        """Scan `path` on a worker thread; stale results are dropped."""
        self.path = path
        self.path_label.text = path
        self.status_label.text = "Scanning…"
        self.list_box.clear_widgets()
        self.rows = []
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
        if not rows:
            self.list_box.add_widget(self.empty_label)
            self._update_fix_label()
            return
        for row in rows:
            self.list_box.add_widget(FileRowWidget(row, self))
        self._update_fix_label()

    def _update_fix_label(self):
        selected = sum(1 for row in self.rows if row.selected)
        if not self.rows:
            self.status_label.text = "No media files found."
            self.fix_btn.text = "Fix timestamps"
            self.fix_btn.disabled = not self.rows
            return
        self.fix_btn.text = f"Fix timestamps ({selected})"
        self.fix_btn.disabled = selected == 0
        mismatches = sum(1 for row in self.rows if row.mismatch)
        self.status_label.text = (
            f"{len(self.rows)} file(s) — {mismatches} mismatched"
        )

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
        self.fix_btn.disabled = True
        self.back_btn.disabled = True
        self.recursive_btn.disabled = True
        self.cancel_btn.disabled = False
        self.cancel_btn.opacity = 1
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
            self.status_label.text = (
                f"Processing 0/{event.get('total', 0)}…"
            )
        elif kind == "current":
            name = event.get("name", "")
            self.status_label.text = f"Processing {event.get('index', 0) + 1}: {name}"
        elif kind == "file":
            result = event.get("result")
            if result is not None:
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

    def _finish_batch(self):
        self._processor = None
        self._poll_event = None
        self.fix_btn.disabled = False
        self.back_btn.disabled = False
        self.recursive_btn.disabled = False
        self.cancel_btn.disabled = True
        self.cancel_btn.opacity = 0
        # Refresh embedded dates so the list reflects what was written.
        if self.path is not None:
            self.load(self.path)


# --- application ------------------------------------------------------------------


class MDStudioApp(App):
    title = config.APP_NAME

    def build(self):
        settings = load_settings()
        engine_name = settings.get("metadata_engine")
        engine = create_engine(engine_name)
        if IS_ANDROID and not engine.is_available():
            # A stale ExifTool preference on a phone: fall back to built-in.
            engine = create_engine("python")
        self.settings = settings
        self.engine = engine

        manager = ScreenManager()
        manager.add_widget(PermissionScreen(self))
        manager.add_widget(FolderPickerScreen(self))
        manager.add_widget(FilesScreen(self))
        self.sm = manager

        if IS_ANDROID and not all_files_access_granted():
            manager.current = "permission"
        else:
            manager.current = "picker"
        return manager

    def open_folder(self, path):
        """Hand a folder to the Files screen and navigate there."""
        self.sm.current = "files"
        self.sm.get_screen("files").load(path)

    def on_android_back(self):
        """Hardware/gesture Back: Files → picker, then let the app exit."""
        if self.sm.current == "files":
            self.sm.current = "picker"
            return True
        return False


def run_android():
    """Entry point called from main() inside the APK."""
    from utils.logger import setup_logging

    setup_logging()
    MDStudioApp().run()