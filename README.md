# MD Studio

**Fix the dates inside your media files — in bulk, with proof.**

MD Studio is a Windows desktop application for inspecting, editing, and
batch-fixing the timestamp metadata embedded in images and videos. It exists
for one core problem: media whose embedded dates disagree with the filesystem
date, so tools like Google Photos display the wrong moment (often "now", the
upload time) instead of when the media was actually created.

The project began with a single command-line fix:

```
exiftool "-AllDates<FileModifyDate" "-MediaCreateDate<FileModifyDate" -overwrite_original .
```

MD Studio turns that workflow into a safe, visible application: preview every
change before writing, verify every write by re-reading, keep a one-time
backup, and record the history of every batch.

**New here with the Google Photos date problem?** Start with the step-by-step
[Google Photos Guide](GOOGLE_PHOTOS_GUIDE.md).

---

## Screenshots

**File Explorer** — list view with the metadata preview docked on the right;
mismatched timestamps are highlighted in yellow:

![File Explorer](assets/screenshots/explorer.png)

**Tile grid** — the same folder as tiles with thumbnails (the choice is
remembered between launches):

![Grid view](assets/screenshots/explorer-grid.png)

**Metadata Editor** — pick source and destination tags, then run the batch:

![Metadata Editor](assets/screenshots/metadata-editor.png)

**Dashboard** — engine status, folder stats, last batch, recent activity:

![Dashboard](assets/screenshots/dashboard.png)

---

## Features

- **File Explorer** — browse a folder (optionally recursive), see icons,
  sizes, and media types; switch between a plain list and a tile grid with
  image thumbnails (the choice is remembered); select files to inspect.
- **Metadata preview** — docked beside the Explorer list: filesystem
  timestamps next to embedded timestamps, with mismatches highlighted in
  yellow.
- **Metadata Editor** — pick a source timestamp (the filesystem modify or
  create time, or any embedded tag) and one or more destination tags, then
  batch-process the loaded folder with live progress,
  completed/failed/skipped counters, pause/resume and cancel (only at file
  boundaries), and a colour-coded activity log.
- **Verification** — every successful write is re-read and compared; a file
  whose tags did not take is reported as failed with the offending tags.
- **History** — every finished batch is recorded (capped at 100 jobs) with
  source, destinations, counts, elapsed time, and exportable plain-text
  reports.
- **Backup before write** — a one-time `.bak` copy is made beside each file
  before its first modification; existing backups are never overwritten.
  Disable in Settings if disk space is tight.
- **Restore backups** — a button on the Metadata Editor page copies every
  `.bak` sibling back over its original (recreating missing originals),
  reports counts, and asks whether to delete the backups afterwards.
- **Themes & shortcuts** — dark/light themes, Ctrl+1..5 page switching,
  Ctrl+R update check.

## How a batch works

1. For each file, MD Studio reads its current embedded timestamps.
2. It computes the planned old → new values (source tag → destination tags)
   and skips files that already match.
3. It creates the `.bak` backup once, then writes the tags in place.
4. It re-reads the file and verifies every destination took its new value.
5. The result (completed / failed / skipped, with reasons) is logged, and
   the job is recorded in History.

Unsupported destinations are handled honestly: if a format cannot store a
tag, the file is processed with the supported tags and the result says so —
for example `Applied 3 tag(s), verified. MediaCreateDate not writable in
PNG.`

## Supported formats and writable tags

| Format family | DateTimeOriginal | CreateDate | ModifyDate | MediaCreateDate |
|---|---|---|---|---|
| JPEG / PNG | yes | yes | yes | **no** (no such field in the format) |
| MP4 / MOV / M4V (QuickTime family) | yes | yes | yes | yes (all tracks) |
| HEIC / HEIF | yes | yes | yes | **no** (no such field in the format) |
| MKV / WebM | planned (pure-Python engine) | | | |

Unknown formats are treated as fully writable, so nothing regresses for
formats that have not been measured.

## Running from source

Requirements: Python 3.10+ on Windows or macOS.

Windows:

```
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe main.py
```

macOS:

```
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python main.py
```

Dependencies are intentionally minimal: **CustomTkinter** (UI) and **Pillow**
(icon tinting only). The metadata engines add no further packages. On macOS,
the built-in Python engine fixes MP4/MOV/M4V videos and JPEG/HEIC photos with
no extra installs; for other formats, install ExifTool (`brew install
exiftool`) or use the in-app updater on the Settings page.

## Building the executables

Windows:

```
powershell -ExecutionPolicy Bypass -File scripts\build_exe.ps1
```

Produces `dist\MD Studio\MD Studio.exe` (one-folder build). Bundled resources
(`assets/`, `tools/`) ship alongside the executable; user data
(`settings.json`, `logs/`) is written next to the `.exe` (falling back to
`%LOCALAPPDATA%\MD Studio` when that directory is not writable, e.g. an
install under Program Files). The script uses the project venv when present
and falls back to `python` on PATH otherwise.

For the installer build, compile the Inno Setup script after the executable
build (Inno Setup 6 required):

```
iscc /DMyAppVersion=1.1.0 scripts\installer\setup.iss
```

Produces `dist\MD-Studio-Setup-<version>.exe` (installs to Program Files,
Start Menu shortcut, optional desktop icon, uninstaller).

macOS (any Mac with Python 3.10+; PyInstaller cannot cross-compile):

```
bash scripts/build_mac.sh
```

Produces `dist/MD Studio/MD Studio.app` (one-folder build). User data lives
in `~/Library/Application Support/MD Studio`, so the bundle itself is never
written to. ExifTool is not bundled: the built-in engine covers MP4/MOV,
JPEG and HEIC with zero installs, and a system or Homebrew `exiftool` is
picked up from PATH when present.

### Running the downloaded .app (Gatekeeper)

A `.app` downloaded from the internet is quarantined by macOS the first time.
If it refuses to open with "MD Studio cannot be opened because the developer
cannot be verified": select the app in Finder, **right-click → Open**, and
confirm once. After that it opens normally.

## Cutting a release

1. Commit everything you want in the release.
2. Tag it and push the tag:
   ```
   git tag v1.1.0
   git push origin main
   git push origin v1.1.0
   ```
3. The **Release** workflow (`.github/workflows/release.yml`) builds on
   GitHub's runners and publishes the GitHub Release — no manual steps:
   - `MD-Studio-<tag>-windows-portable.zip` — extract, run `MD Studio.exe`
     inside the folder (keep the folder intact: the executable needs the
     `_internal/` directory beside it).
   - `MD-Studio-Setup-<tag>.exe` — installer; installs MD Studio with a
     Start Menu shortcut and an uninstaller.
   - `MD-Studio-<tag>-macos-arm64.zip` — Apple Silicon Macs (M1 and newer).
   - `MD-Studio-<tag>-macos-intel.zip` — Intel Macs.
   Both Mac zips contain `MD Studio.app`; keep the folder intact and see the
   Gatekeeper note above for the first launch.

Manual alternative: **Releases → Create a new release**, choose the tag, and
upload the zips you built yourself.

## Metadata engines

MD Studio is dual-engine by design:

- **ExifTool engine (default)** — drives the ExifTool executable (bundled
  copy preferred, system `exiftool` on PATH as fallback). Proven, covers
  every supported format today.
- **Python (built-in) engine** — zero new dependencies and no executable
  needed at all. Reads and writes MP4 / MOV / M4V natively via a hand-rolled
  ISO-BMFF box walker, JPEG via a hand-rolled marker/TIFF parser, HEIC via a
  hand-rolled ISO-BMFF/HEIF container parser, and PNG via chunk-level
  tIME/tEXt/eXIf writes over the same Exif-TIFF machinery: timestamps are
  patched in place, so a 12 GB clip is fixed in milliseconds and the media
  payload is never rewritten. MKV/WebM support is planned next.

The engine is selectable in **Settings**; the UI and core processing depend
only on the `core/engines` interface, never on a concrete engine.

## Settings

Stored in `settings.json` next to the app. On Windows, a frozen build whose
executable directory is not writable (e.g. an install under Program Files)
falls back to `%LOCALAPPDATA%\MD Studio`, so settings and logs always persist.

| Key | Default | Meaning |
|---|---|---|
| `appearance` | `dark` | Theme (`dark` or `light`). |
| `recursive_scan` | `false` | Explorer subfolder scan default. |
| `metadata_engine` | `exiftool` | Active metadata engine. |
| `backup_before_write` | `true` | Create `.bak` backups before first write. |

## Android app

MD Studio runs on Android too (Phase F): a Kivy port of the core flow —
pick a folder, review filesystem vs embedded dates, and batch-fix timestamps.
It ships as a debug APK attached to every release; sideload it by opening the
APK on the phone.

- On first launch, grant **All files access** (Android 11+ requires this for
  the app to read your media folder; the app walks you to the system page).
- Folder selection is an in-app navigator over your shared storage with
  quick-access shortcuts (DCIM, Pictures, …) and persisted recent folders —
  no file-picker dialog needed.
- The file list has a search field, filter chips (All / Mismatched /
  Matched / No dates), media tiles with thumbnails where Kivy can decode
  the format, mismatch/match chips, per-file detail popups, and
  select-all / select-mismatches / clear shortcuts.
- **Restore backups** works like on desktop: find `.bak` siblings, confirm,
  copy back, then one question about deleting the backups (kept by default).
- Finished batches and restores trigger a MediaStore rescan so gallery apps
  show the new dates immediately.
- Settings screen: dark/light theme (same palettes as desktop), scan and
  backup defaults, engine info and switching.
- The **built-in Python engine** is the default on Android (it covers
  MP4/MOV/M4V, JPEG, HEIC and PNG with zero external dependencies);
  ExifTool and Perl do not ship inside an APK.
- Backup-before-write, verification, and history all behave exactly as on
  desktop — the same `core/` logic powers both UIs.

Building the APK locally (Linux or WSL required by python-for-android):

```
pip install buildozer
buildozer -v android debug
```

The APK lands in `bin/`. CI (`.github/workflows/android.yml`) builds it
automatically on every published release; it also accepts a `ref` input so
you can dispatch it with `ref=main` to build newer sources while still
attaching the APK to a release tag.

All CI APKs are signed with the repo's stable `mdstudio-debug.keystore`, so
installing a newer APK over an older one upgrades in place. APKs built
before this keystore existed carry a different signature — uninstall the
old app once before installing one of these.

## Project layout

```
main.py               entry point (dispatches desktop vs Android)
config.py             colours, navigation, extensions, paths, platform flags
core/                 pure logic: scanner, metadata, plans, batches,
                      verification, capabilities, engines/
ui/                   CustomTkinter pages: dashboard, explorer (with the
                      metadata preview), metadata editor, history, settings,
                      main window
androidui/            Kivy Android UI (flow.py = pure logic, app.py = UI)
utils/                logging, history, settings, icon helpers
assets/               icons and README screenshots
tools/                bundled exiftool.exe
scripts/              build and icon tooling
buildozer.spec        Android packaging configuration
```

## Credits

- **ExifTool** by Phil Harvey — the original engine behind this project and
  its default engine. Dual-licensed under the Artistic License or the GNU
  GPL. https://exiftool.org
- **CustomTkinter** by Tom Schulce — modern-looking Tkinter widgets.
  https://github.com/TomSchulke/customtkinter
- **Pillow** — Python Imaging Library fork, used only for icon tinting.
  https://python-pillow.org
- **PyInstaller** — freezes the app into a Windows executable.
  https://pyinstaller.org
- **Python** — the language this is written in. https://python.org

## License

MIT — see [LICENSE](LICENSE). Third-party components retain their own
licenses as noted above.