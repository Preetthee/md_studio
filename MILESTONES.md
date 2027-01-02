# MD Studio — Milestone Plan (Mentor Mode)

> Working document. Preetthee implements each phase; the assistant provides
> specs, reviews code, and helps debug. Move to the next phase only after
> the current one passes its acceptance criteria.
>
> Source of truth for project identity/goals: `MetaStudio_Project_Context.md`.
> UI target: the approved mockup (sidebar "WORKSPACE" nav, header with
> ExifTool badge, File Explorer page with folder card / file list /
> Metadata Preview, bottom status bar).

## Roadmap

| Phase | Covers | Files | Status |
|-------|--------|-------|--------|
| 1 — App shell | M1 (rework) | `config.py`, `ui/sidebar.py`, `ui/main_window.py` | **Implemented** |
| 2 — File Explorer core | M3 | `core/scanner.py`, `ui/file_browser.py`, `config.py`, `ui/main_window.py` | **Implemented** |
| 3 — Metadata engine | M2 completion + M4 core | `core/exiftool.py`, `core/metadata.py` | **Implemented** |
| 4 — Metadata Viewer page | M4 UI | `ui/metadata_panel.py`, `ui/main_window.py` | **Implemented** |
| 5 — Metadata editor | M5 | `core/processor.py`, `ui/editor_panel.py`, `ui/main_window.py` | **Implemented** |
| 6 — Processing engine | M6 | `core/processor.py`, `ui/monitor_panel.py`, `ui/file_browser.py`, `ui/main_window.py` | **Implemented** |
| 7 — Verification and history | M7 | `core/verifier.py`, `utils/logger.py`, `ui/history_panel.py`, `core/processor.py`, `ui/monitor_panel.py`, `ui/main_window.py`, `main.py` | **Implemented** |
| 8 — Polish | M8 | `config.py`, `utils/settings.py`, `utils/icons.py`, `ui/settings_panel.py`, `ui/main_window.py`, `ui/file_browser.py`, `core/exiftool.py`, `utils/logger.py`, `scripts/build_exe.ps1` | **Implemented** |
| A — Engine seam & rename | Dual-engine plan A | `core/engines/*`, `core/metadata.py`, `core/processor.py`, `core/verifier.py`, `utils/settings.py`, `ui/*`, `config.py`, `scripts/build_exe.ps1` | **Implemented** |
| C1 — Quick UX wins | Preetthee feedback 1, 3, 8 | `ui/monitor_panel.py`, `ui/settings_panel.py`, `ui/main_window.py`, `core/engines/*` | **Implemented** |
| C2 — Explorer performance | Preetthee feedback 2, 5 (partial) | `ui/file_browser.py` | **Implemented** |
| C3 — Explorer info + viewer merge | Preetthee feedback 4, 5 | `ui/file_browser.py`, `ui/metadata_panel.py`, `config.py`, `ui/main_window.py`, `utils/settings.py` | **Implemented** |
| C4 — Color scheme redesign | Preetthee feedback 6 | `config.py`, `ui/*` | **Implemented** |
| C5 — Dashboard | Preetthee feedback 7 | `ui/dashboard_panel.py`, `ui/main_window.py` | **Implemented** |
| B — Pure-Python engine (MP4/MOV) | Dual-engine plan B | `core/engines/python_engine.py`, `core/engines/__init__.py`, `README.md` | **Implemented** |
| D1 — JPEG in the built-in engine | Dual-engine expansion | `core/engines/jpeg_exif.py`, `core/engines/python_engine.py`, `README.md` | **Implemented** |
| D2 — HEIC in the built-in engine | Dual-engine expansion | `core/engines/heic_exif.py`, `core/engines/tiff_core.py`, `core/engines/python_engine.py`, `core/capabilities.py`, `README.md` | **Implemented** |
| Windows console-flash fix | Preetthee report | `core/engines/exiftool_engine.py` | **Implemented** |
| R — Rust gpui desktop port | Desktop parity with the Python app | `rust_app/` | **Implemented (v1.5.0)** |
| A2 — Android UI overhaul | Preetthee feedback 2026-12-26 | `androidui/*`, `utils/settings.py`, `.github/workflows/android.yml` | **Implemented — awaiting device feedback** |
| N2 — Rust grid view + thumbnails | Preetthee plan 2026-12-27 | `rust_app/*` | **Implemented — awaiting on-device acceptance** |
| S1 — Sentry crash reporting | Preetthee request 2026-12-27 | `utils/telemetry.py`, `config.py`, `main.py`, `androidui/app.py`, `ui/main_window.py`, `buildozer.spec`, `requirements.txt` | **Implemented — verified by test error** |
| N3 — Android history viewer | Preetthee plan 2026-12-27 | `androidui/app.py`, `androidui/flow.py` | **Implemented — awaiting on-device acceptance** |
| P1 — Python desktop Charcoal & Amber UI + crash-proofing | Preetthee request 2026-12-31 | `config.py`, `main.py`, `ui/theme.py`, `ui/*`, `utils/telemetry.py`, `utils/logger.py`, `utils/settings.py`, `scripts/build_exe.ps1` | **Implemented — released in v2.0.0** |
| P2 — Python desktop multi-select, resize perf, animations, async restore | Preetthee request 2027-01-01 | `core/metadata.py`, `ui/file_browser.py`, `ui/main_window.py`, `ui/monitor_panel.py`, `ui/sidebar.py`, `ui/theme.py` | **Implemented — released in v2.0.0** |
| R1 — v2.0.0 release (desktop v2 + native Android v2) | Preetthee go-ahead 2027-01-02 | `.github/workflows/android.yml`, `.github/workflows/release.yml`, `HANDOFF.md`, `MILESTONES.md` | **Released — tag v2.0.0** |
| B1 — Bug-hunt fixes (timezone offsets, EXIF rebuild, HEIC/PNG robustness) | Preetthee request 2027-01-02 | `core/engines/*`, `core/metadata.py`, `core/processor.py`, `HANDOFF.md`, `MILESTONES.md` | **Implemented** |

## Phase H - Native Android v2 rewrite (Kotlin + Jetpack Compose, implemented 2026-12-30; on-device verification pending)

Preetthee requested a native Android rewrite of MD Studio in Kotlin +
Jetpack Compose (Material 3 Expressive) as v2.0.0 with feature parity to
the Kivy v1.6.1 app. Lives in `android/`; Kivy `androidui/` and
`buildozer.spec` stay until parity is verified; Python/Rust desktop builds
are unaffected.

- **Toolchain:** Gradle 9.7.1, AGP 9.5.3 (built-in Kotlin, no Kotlin
  Android plugin), Compose compiler plugin 2.5.0, compileSdk 37.1,
  targetSdk 36, minSdk 24, Compose BOM 2026.12.00 (Material3 1.5.0),
  lifecycle 2.11.1, activity-compose 1.13.1, coil3 3.7.0 + coil-video,
  exifinterface 1.4.2, sentry-android 8.54.0.
- **Packaging/signing:** applicationId `org.preetthee.mdstudio`,
  versionCode `200000001` (> v1.6.1's `102410601`; bumped for the
  desugaring crash fix), versionName `2.0.0`; debug and release both
  signed with the committed `mdstudio-debug.keystore`
  (cert SHA-256 `4e34b531…f96007`) for in-place upgrade over v1.6.1.
  Verified with `aapt2 dump badging` and `apksigner verify --print-certs`.
- **Sentry:** DSN baked into `BuildConfig.SENTRY_DSN`, release
  `md-studio-android@<versionName>`, environment production/development,
  traces 0.1 prod / 1.0 debug. Manual init in `MdStudioApplication` only
  (auto-init disabled), wrapped in try/catch, debug logging in debug
  builds, thread + stacktrace attached, `ACCESS_NETWORK_STATE` declared,
  ViewModel I/O failures captured and handled gracefully.
- **Crash fix (2026-12-30):** Preetthee reported the first v2 APK
  crashed. Cause: `java.time` used in `HistoryStore`/`Metadata`/`Models`
  without core library desugaring, crashing at startup on Android 7/8
  (API 24/25, `NoClassDefFoundError`). Fixed with
  `isCoreLibraryDesugaringEnabled = true` +
  `com.android.tools:desugar_jdk_libs:2.1.5`; lint `NewApi` 67 → 0
  (0 errors total).
- **UI/flow (`ui/`):** `MdStudioViewModel` state machine (screens Access,
  Picker, Files, Settings, History; restore/delete/clear-history dialogs;
  file detail sheet; snackbar toasts) mirroring `androidui/app.py` and
  `androidui/flow.py` labels/statuses/back behavior. "Charcoal & Amber"
  Material 3 Expressive theme, dark/light.
- **Storage (`storage/`):** SAF folder picker primary (`OpenDocumentTree`
  + persisted tree URI, `PfdRandomAccess` pread/pwrite/ftruncate) with
  optional All-files access / legacy permissions for direct paths
  (`FileRandomAccess`, direct mtime/ctime). `.bak` backup/restore/delete
  and direct-only media rescan.
- **Engine (`engine/`, `core/`):** Kotlin port of the Python built-in
  engine: TIFF/EXIF, JPEG, PNG (eXIf/tEXt/iTXt/zTXt), HEIC/HEIF, MP4/MOV;
  `BatchProcessor`, history and settings stores mirror Python behavior.
- **Verification:** 42 JVM unit tests pass (Core 11, Processor 12, Data
  Models 6, Engine 12, Differential 1); optional
  `DifferentialParityTest` (`MD_DIFF_CASES`) replays 46 Python-recorded
  fixtures with byte-exact match on reads, errors and writes. Debug +
  release APKs build (`android/app/build/outputs/apk/`).
- **Emulator verification (2026-12-30):** API 24 (Android 7.0) and API 36
  (Android 16) cold-start both APKs to the Access screen; on API 24 the
  release build scanned `/sdcard/DCIM/Camera` in direct mode, flagged a
  wrong EXIF date, fixed it and wrote the `.bak` backup; the debug APK
  upgraded in place over the earlier release build (versionCode
  `200000001`). Sentry envelopes delivered (`Envelope sent successfully`)
  and release `md-studio-android@2.0.0` now appears in
  `md-studio-bi/md-studio-android` with 100% crash-free sessions.
- **Not done yet:** real-device testing on Preetthee's phone (SAF picker,
  thumbnails, batch cancel/restore, theme/settings, upgrade over v1.6.1),
  CI workflow for the Gradle build, release publishing (waits for
  Preetthee's go-ahead after on-device parity checks).

## Phase P1 - Python desktop "Charcoal & Amber" UI + crash-proofing (implemented 2026-12-31; local exe 2.0.0, not released)

Preetthee asked for the Python desktop app (`main.py` + `ui/`,
CustomTkinter — not the Rust app) to match the Kotlin/Jetpack Compose
Android v2 look, be crash-proofed with Sentry reporting intact, and have
its Windows exe rebuilt. `rust_app/`, `androidui/`, `buildozer.spec` and
`android/` were left untouched.

- **Theme/design system:** `config.py` dark/light palettes gain Material 3
  tokens (surface roles, primary/secondary/tertiary/error, outline,
  warning colors) while keeping every historical key; new `ui/theme.py`
  provides shared typography, radii (8/12/18/22/28), cards, tonal buttons,
  chips, status dots, icon discs, option menus, switches, checkboxes,
  dividers and datetime formatting. Sidebar ("WORKSPACE" nav, amber active
  pill), window shell/status bar (ExifTool status pill), Dashboard, File
  Explorer (list/grid + empty state), Metadata Preview, Metadata
  Editor/Monitor, History and scrollable Settings were all restyled. Fixed
  Settings switches rendering in the wrong parent, light-mode root/card
  background seams, and the Explorer empty state being clipped on the
  initial page.
- **Crash-proofing:** `main.py` sets up logging + Sentry first, installs
  main- and worker-thread exception hooks
  (`telemetry.install_exception_hooks`), catches startup/main-loop
  failures (log, Sentry capture, flush, native `MessageBoxW` with Tk
  fallback, exit 1) and always flushes telemetry on exit. Scan/thumbnail/
  metadata workers, queue polls, event handlers and callbacks are guarded
  across all panels; a processor crash ends the batch cleanly as a failed
  job; malformed `history.json` / `settings.json` records are tolerated;
  each page in `MainWindow.build_pages` falls back to an in-place "Section
  unavailable" card with Reload instead of taking the app down. Media I/O
  stays off the Tk main thread.
- **Sentry:** source events verify `md-studio-desktop@dev`,
  `component=desktop`, environment development; a deliberate
  startup-failure probe on a copy of the frozen exe verified
  `md-studio-desktop@2.0.0`, `component=desktop`, environment production,
  platform win32. Both report to the shared DSN project
  `md-studio-bi/md-studio-android` (separated by release prefix and
  `component` tag). Verification issues were resolved afterwards.
- **Verification:** `compileall` + `pyflakes` clean; source GUI smoke
  across all pages, grid/list toggle, malformed history/settings,
  light/dark rebuild, page-build fallback and callback error paths; real
  ExifTool batch on temp JPG copies (2 files completed, metadata verified,
  `.bak` backups created, History entry recorded) plus a synthetic
  processor crash; thread/main/startup exception hook tests. Frozen exe
  launched and screenshotted (ExifTool v13.64 connected), clean exit 0.
- **Build output (local, gitignored, not released):**
  `dist/MD Studio/MD Studio.exe` 7,145,945 bytes, sha256
  `7934d0c1…e0dd9d`, `dist/MD Studio/version.txt` = `2.0.0`
  (`scripts/build_exe.ps1 -Version 2.0.0`), with bundled
  `_internal/assets` and `_internal/tools/exiftool.exe`.
- **Not done yet:** publishing the desktop 2.0.0 exe (waits for
  Preetthee's explicit go-ahead); README screenshots still show the prior
  UI; real-device Android testing remains pending.

## Phase P2 - Python desktop UX pass: multi-select, resize perf, animations, async restore (implemented 2027-01-01; local exe 2.0.0, not released)

Preetthee asked for mobile-style multi-file selection like the Android v2
Files screen, lag-free window resizing, and smooth UI transitions in the
Python desktop app (`main.py` + `ui/`, CustomTkinter). `android/`,
`rust_app/`, `androidui/` and `buildozer.spec` were left untouched.

- **Multi-select:** per-row and per-tile checkboxes matching Android v2;
  toolbar has `Select all`, `Select mismatches`, `Clear`, and an
  `N of M selected` label; every freshly scanned file starts selected so
  batch-all still works. Selection is stored as a set of path keys
  (`selected_paths`), independent of the preview `selected_file`, so it
  survives view switches and grid reflow. Status bar counts selected files;
  Monitor shows `Scope: M of N selected`. Monitor batches and Restore
  Backups operate on checked files; starting a batch with loaded files and
  an empty selection logs a yellow message instead of running.
- **Date-status chips:** background worker (`read_metadata_json_many`,
  25-file chunks) computes `mismatch` / `match` / `no date` per file from
  `get_timestamp_fields` + `compare_timestamps`; chips in list rows and grid
  tiles. `Select mismatches` re-applies after an in-flight check; finished
  jobs trigger `refresh_mismatch_check`; selection is preserved.
  `core/metadata.py::_matches` compares second-precision wall clocks and
  accepts ExifTool's rounded-up second so fixed files report `match`
  (parity with Android v2 `withNano(0)`).
- **Resize performance:** debounced/coalesced `<Configure>` handling
  (Explorer 220 ms, window 140 ms); canvas window resized only on actual
  width/height change; scrollbar updates skipped while a resize is pending.
  Grid reflow repositions existing tiles and keeps a bounded tile pool
  around the viewport instead of rebuilding every tile; list keeps an
  overscan band of rows. Explorer hides the 344 px Metadata Preview column
  below an 880 px split width and restores it when widened; list header has
  a DATE column aligned with rows.
- **Animations:** `ui/theme.py` self-cancelling Tk `after` helpers
  (`animate`, `animate_number`, `animate_color`, ease-out cubic,
  `MD_STUDIO_DISABLE_ANIMATIONS=1` kill switch). Used for page slide-in
  transitions (`place` with `pack` fallback), sidebar pill cross-fade,
  status bar color tween, and Monitor progress easing; rapid inputs settle
  on the final page/pill.
- **Async restore:** backup search, restore copies and optional `.bak`
  cleanup run on daemon workers with 60 ms polling and generation guards;
  dialogs/log updates stay on the UI thread. Restore is scoped to selected
  files (whole loaded folder only when none selected); busy guard refuses
  re-entry; teardown cancels polls/animations.
- **Verification:** `compileall` clean, `pyflakes` clean on changed files
  (pre-existing warnings remain in untouched core modules); GUI smoke
  45/45 PASS; integration 34/34 PASS (real ExifTool selected-only batch,
  mismatch refresh, async restore scoping/deletion, disabled-animation
  snaps, light/dark rebuild); fallback + exception hook regression PASS;
  240-file bench: list resize 1.9 ms total over 18 steps, grid first pass
  208 ms (tile creation) then 2.9 ms, bounded 42-tile pool; screenshots
  reviewed at 1280/960.
- **Build output (local, gitignored, not released):**
  `dist/MD Studio/MD Studio.exe` 7,171,472 bytes, sha256
  `4f2a2726…4c7039`, `version.txt` = `2.0.0`; frozen launch verified with
  clean exit 0.
- **Not done yet:** publishing the desktop 2.0.0 exe (waits for
  Preetthee's explicit go-ahead); README screenshots; real-device Android
  testing remains pending.

## Release v2.0.0 - Python desktop v2 + native Android v2 (released 2027-01-02)

Preetthee approved the next git release after the desktop UX pass. Tag
`v2.0.0` at `a504a70`; release
https://github.com/Preetthee/md_studio/releases/tag/v2.0.0.

- **CI changes:** `android.yml` now builds the native Android v2 Gradle
  release APK (JDK 21 + runner Android SDK, `:app:assembleRelease`), verifies
  signature/version, and uploads `MD-Studio-<tag>-android.apk`; it supports
  `dry_run` for build-only checks. The old Kivy buildozer job was replaced
  for release assets. `release.yml` notes were rewritten for v2.0.0
  (desktop Python 2.0.0 + native Android 2.0.0; Rust exe omitted, crate
  unchanged at 1.6.1).
- **CI runs:** Android dry run `53203873865` success; Release
  `53204407573` success; Android release `53204556722` success.
- **Assets:**
  - `MD-Studio-Setup-2.0.0.exe` — 18,249,502 bytes, sha256
    `750f8b05fc28c1d8aa0205083bfe0c1c78806d01e4f1c400cd63ce78becfbc46`.
  - `MD-Studio-v2.0.0-windows-portable.zip` — 23,477,700 bytes, sha256
    `783b9522cc617bcc371ccd3fbf3ccd871380ce71ef7ad01ac2074163c584e676`.
  - `MD-Studio-v2.0.0-macos-arm64.zip` — 19,826,777 bytes, sha256
    `ff8da9e81934dedc336bc80936962b27529a10051aecc1981467fb958d384c10`.
  - `MD-Studio-v2.0.0-macos-intel.zip` — 21,232,917 bytes, sha256
    `aa4746cff8783cbb6d45f5c4c19ab98f375155002b9c7df1b9caf4dda80aa5fe`.
  - `MD-Studio-v2.0.0-android.apk` — 18,143,175 bytes, sha256
    `0e6e621b33fc10e9466423d7e26f66f4be50197b17a0a3da95b273d057bcbdba`.
- **Verification:** all five asset digests match GitHub's sha256; Windows
  portable zip `version.txt` = `2.0.0` and extracted build launches/exits 0;
  Setup ProductVersion `2.0.0`; macOS zips `version.txt` = `2.0.0`;
  Android APK signed with stable cert `4e34b531…f96007`, package
  `org.preetthee.mdstudio`, versionName `2.0.0`, versionCode `200000001`.
  Release body cleaned via API after creation.
- **Remaining user-side:** real-device Android checks and refreshed README
  screenshots.

## Phase B1 - Bug-hunt fixes (implemented 2027-01-02, Preetthee request)

Preetthee asked for testing plus a bug hunt based on real-world
ExifTool/Google Photos date problems. No open issues existed on GitHub or
Sentry, so the work combined online research (QuickTime UTC handling,
EXIF 2.31 offset tags, gallery date precedence) with local reproduction on
real downloaded JPEG/HEIC samples, a real MP4 and synthetic containers.
Fixes:

- **QuickTime UTC (video timezone bug):** `ExifToolEngine.execute_command`
  now prepends `-api QuickTimeUTC=1`; `python_engine` stores QuickTime
  dates as UTC seconds since 1904 (naive local -> UTC, aware -> UTC) and
  formats reads back in local wall clock so both engines agree and
  Google Photos shows the local time.
- **Offset-time sync:** `tiff_core` gained `OFFSET_TAGS`,
  `OFFSET_FOR_DATE`, `existing_offset_tags`, `existing_date_tags`,
  `resolve_target_values` and `build_updates`; JPEG/HEIC/PNG writers and
  `processor.build_exiftool_args` update existing `OffsetTime*` tags to
  match the written date's offset. Missing offset tags are not created.
- **EXIF rebuild overhaul (`tiff_core.py`):** correct type sizes, recursive
  sub-IFD parse, IFD1/thumbnail preservation on rebuild, ExifIFD creation,
  pointer relocation, alignment; writers guard overflow/malformed data.
- **HEIC robustness (`heic_exif.py`):** missing-Exif creation appends a
  proper `mdat` box (closing open-ended tail boxes first); empty/unparseable
  single-extent Exif items are repointed at a fresh payload; growth updates
  all mdats and handles method-1 idat-relative extents correctly.
- **PNG parity (`png_exif.py`):** all duplicate tIME/tEXt/eXIf chunks are
  rewritten; tEXt offset uses `+06:00`; existing eXIf ModifyDate/CreateDate
  are synced with the chunk values.
- **Verification:** `md_new_smoke.py` and `md_v3_extra.py` pass; 22 real
  JPEG/HEIC samples pass both engines with ExifTool `-validate OK`, no
  added warnings, thumbnails/EXIF fields/PIL decoding intact; MP4 timezone
  probe passes both engines; 32 malformed media files produced no raised
  exceptions; pyflakes and compileall clean. Android/Rust untouched; no new
  release/tag.

## Next milestones (planned 2026-12-27, Preetthee-approved ordering)

> Sequencing rationale: the Android overhaul is on-device unverified, so its
> feedback gates further Android work; the Rust grid view is the largest
> remaining parity gap and is self-contained; the Android history viewer is
> a cheap win (data already recorded); then cut v1.6.0 so the new Android UI
> ships under its own version instead of riding on v1.5.0.

### N1 — Android feedback verification (gate for N3)

User installs the crash-fixed APK (stable-signature build from `main`) and
reports back. Nothing Android-heavy starts until this passes.

- [ ] App launches past the splash into the folder picker (no crash).
- [ ] Upgrading over a previously installed MD Studio APK works in place
      (one-time uninstall of any pre-keystore install is acceptable).
- [ ] Folder navigation, scanning, batch fix, restore-backups flow, theme
      switch, and settings all behave as designed.
- [ ] Google Photos shows the corrected dates after a batch + rescan.

### N2 — Rust desktop: grid view + thumbnails (parity gap) — IMPLEMENTED

The v1.5.0 Rust port shipped list view only; the Python desktop app has had
grid + Pillow thumbnails since C3. Closed the gap in `rust_app/`:

- `explorer_view` setting ("list"/"grid", validated in `load_settings`,
  same policy as `utils/settings.py`); toolbar toggle button labeled with
  the mode it switches TO (`▦ Grid` / `☰ List`, mirroring C3's
  `_TOGGLE_LABELS`); selection is index-based, so it survives mode switches.
- Grid tiles mirror `ui/file_browser.py` exactly: TILE 152×172, gap 10,
  thumbnail area 128×84, `_truncate(name, 18)` keeping the extension,
  "size · YYYY-MM-DD" meta line, `warn_bg` selection highlight. Rendered
  through `uniform_list` (one item per tile row) — virtualized like the
  list, no eager tile creation.
- Thumbnails: new `image` crate dependency (features matching the Python
  THUMBNAILABLE set; HEIC excluded → keeps the kind icon, same policy);
  one worker thread decodes `thumbnail(128, 84)` off the UI thread;
  results cached by (path, mtime) with a 200-entry oldest-first cap;
  `poll_thumbs` drains them in the existing 100 ms poll loop.
- Verified: `cargo build` clean; launched with `MDS_AUTO_SCAN` in grid mode
  — tiles with colorful thumbnails render across the panel (screenshot
  pixel analysis), list mode regression clean.
- [ ] Toggle persists across restarts; switching modes keeps selection.
- [ ] 300-file folder renders smoothly (virtualized, no eager tile creation).
- [ ] Thumbnails appear for JPG/PNG; icons for HEIC/video.
- [ ] Both themes render tiles correctly (palette parity).

(Implementation done; the four acceptance checks are user-side confirmations
on their machine.)

### N3 — Android: history viewer — IMPLEMENTED

`utils.logger.record_result` already logs every batch and restore on the
phone; there was no viewer. Added `HistoryScreen`, mirroring the desktop
History page:

- Reachable from the folder picker header ("History") and Settings
  → HISTORY → "Open history"; Back / hardware Back returns to whichever
  screen opened it (`app.history_return`), leaving Settings' own
  `return_screen` untouched.
- `androidui/flow.history_job_display(job)` is the pure formatting helper:
  title `finished — Finished|Cancelled`, `source → destinations` (source
  only for restore jobs, which have no destinations), counts + elapsed
  seconds, first five file names (`(+N more)` beyond five). Malformed or
  partial records are tolerated.
- Lists jobs newest first via `utils.logger.get_processing_history`;
  reloads in `on_enter` so a just-finished batch appears immediately;
  Refresh re-reads the store; Clear asks for confirmation, then
  `clear_history()` (writes `[]` to `logs/history.json`) and disables
  itself on an empty list. Empty-state message when nothing is recorded.
- Verified: `py_compile` + `pyflakes` clean; logic checks for batch,
  restore and malformed records plus a temp-store record → newest-first →
  clear roundtrip; stubbed-Kivy smoke (20 checks) exercising screen
  construction, empty state, batch/restore cards, Clear popup
  cancel/confirm, persistence, screen registration, and picker/settings/
  history navigation + hardware Back.
- [ ] Completed batch appears in the list immediately after finishing
      (on-device).
- [ ] Restore-backup jobs appear with their counts (on-device).
- [ ] Clear empties the list and persists (on-device; covered by smoke).

### N4 — Cut v1.6.0 — RELEASED

Release the Android overhaul + any N2/N3 wins under their own version, so
the APK and desktop assets stop riding on v1.5.0.

- [x] `Cargo.toml` + `buildozer.spec` versions handled by the existing tag
      flow; release body documents the Android UI overhaul and signing-key
      change (uninstall-once note).
- [x] All CI jobs green; assets: Windows setup + portable, macOS arm64 +
      intel, Rust exe, Android APK.
- **Shipped (tag `v1.6.0` at `e0bab1f`, release
  https://github.com/Preetthee/md_studio/releases/tag/v1.6.0):**
  - Rust crate bumped 1.5.0 → 1.6.0 (`env!("CARGO_PKG_VERSION")`; built
    locally, `--scan-cli` smoke passed) and attached as
    `md_studio_rs-1.6.0-windows-x64.exe` (40,312,786 bytes).
  - Release body: commit changelog + Android section (UI overhaul,
    Sentry, stable signing key + one-time uninstall note) + Rust desktop
    port section.
  - Release CI run `52138720853`: success (windows-build + both
    macos-build jobs). First run `52136805226` failed macOS because
    `scripts/build_mac.sh` stamped the wrong path; fixed in `e0bab1f`
    (stamps `dist/MD Studio/version.txt`, zipped by release.yml) and tag
    moved.
  - Android CI run `52138890562`: first attempt failed on a transient
    Maven Central `429 Too Many Requests` during Gradle dependency
    resolution; rerun (attempt 2) succeeded. APK asset
    `mdstudio-1.6.0-arm64-v8a-debug.apk` (32,574,717 bytes, sha256
    `18511E1C4CE02715636D2B7203D24D76BBA6F909734582E5B5937CC23A694B2D`)
    verified: HistoryScreen/history_job_display/ScrollView in
    `androidui/*.pyc`, `sentry_sdk` in `libpybundle.so`, DSN +
    `utils/telemetry.pyc` in `assets/private.tar`, `INTERNET` permission,
    manifest versionName `1.6.0`, v2 + v3 signers match the committed
    keystore (cert SHA-256 `4e34b531…f96007`).
  - Windows portable + macOS arm64/intel zips verified to contain
    `MD Studio/version.txt` = `1.6.0` (Sentry release stamping works).
  - Assets: `MD-Studio-Setup-1.6.0.exe` (18,191,108),
    `MD-Studio-v1.6.0-windows-portable.zip` (23,420,732),
    `MD-Studio-v1.6.0-macos-arm64.zip` (19,769,503),
    `MD-Studio-v1.6.0-macos-intel.zip` (21,175,530),
    `md_studio_rs-1.6.0-windows-x64.exe` (40,312,786),
    `mdstudio-1.6.0-arm64-v8a-debug.apk` (32,574,717).
  - On-device checks (N1/N2/N3 acceptance lists) remain user-side.

### Post-N4 Android fix (2026-12-28, user report from v1.5.0 APK)

- **Tofu glyphs:** Kivy's bundled Roboto lacks `← → ⚙ ⚠ ✓` and emoji;
  replaced all UI symbols with plain words/ASCII (`Up`/`Back`,
  `Settings`, `[x]`/`[ ]`, `mismatch`/`match`/`no date`, `IMG`/`VID`/
  `FILE`, history route `->`). Verified against the bundled font cmap:
  no missing glyphs remain in `androidui/app.py` or `flow.py`.
- **ANR ("MD Studio isn't responding"):** removed full-resolution
  `AsyncImage` thumbnails that decoded/uploaded original photos on the UI
  thread when opening a folder; media tile is now an instant ASCII badge.
  Sentry had no error event (ANR is not a Python exception); logs showed
  the user on release 1.5.0 and the session ending at AsyncImage load.
- Verified: py_compile + pyflakes; N3 history smoke (20 checks); new
  glyph/ANR smoke (9 checks). APK rebuilt from `main` (run `52241318841`,
  success) onto the v1.6.0 asset (32,574,717 bytes, sha256
  `579F8073F17C26D1A6547F4E579C096AE6AFAB6FDB35F4AF069F622A65665C3D`);
  pyc contents + stable-keystore signature verified.

### Post-N4 Python desktop fix (2026-12-30, user report)

- **Scroll-wheel blank space:** `ui/file_browser.py` mixed unscaled Tk
  canvas coordinates (`scrollregion`, `canvasy()`, `ROW_HEIGHT` slice
  maths) with CustomTkinter DPI-scaled widget sizes/`place()` offsets.
  On 125–200% displays rows landed past the scrollregion so wheel
  scrolling showed large empty space; at 100% CTk frames also shrank to
  their labels (323×28) instead of full width, misaligning columns.
- **Fix:** scaling-aware list/grid geometry, scrollregion, slice bounds,
  grid column count and wheel step (one list row / grid tile row per
  notch, delta/120); `pack_propagate(False)` + row `relwidth=1.0`;
  `yscrollincrement=1` so `yview_scroll` clamps exactly at the last item.
- **Verified:** py_compile + pyflakes; Tk harness passes at widget scales
  1.0 / 1.25 / 1.5 / 1.75 / 2.0 in list + grid (row/tile sizes,
  full-width rows, bottom flush with last item, top clamp, resize);
  150% screenshots show aligned columns and no blank space. Desktop
  v1.6.0 assets still ship the pre-fix UI; rebuild/release waits on
  Preetthee.

### N6 — Cut v1.6.1 — RELEASED (2026-12-30)

- **Tag `v1.6.1` at `81fec32`**, release
  https://github.com/Preetthee/md_studio/releases/tag/v1.6.1. Includes
  `340861f` (Python Explorer scroll/DPI fix), `4a2ebb7` + `bad0949`
  (Android glyph/ANR fix), and `81fec32` (Rust crate 1.6.0 → 1.6.1 +
  release notes).
- **Release notes:** added Desktop (Python) section for the scroll-wheel/
  full-width row fix; corrected Android section to ASCII kind badges (no
  full-res thumbnails), plain-word controls, History, Sentry, stable
  signing.
- **CI:** Release run `52689331006` success (Windows + macOS arm64 +
  intel); Android run `52689501040` success.
- **Assets verified (all six):**
  - `MD-Studio-Setup-1.6.1.exe` — 18,195,828 bytes, sha256
    `78afad6d…077d`, ProductVersion `1.6.1`.
  - `MD-Studio-v1.6.1-windows-portable.zip` — 23,420,713 bytes, sha256
    `9a3d6030…ab1e`, `MD Studio/version.txt` = `1.6.1`.
  - `MD-Studio-v1.6.1-macos-arm64.zip` — 19,770,302 bytes, sha256
    `516c28fc…3c3b`, version.txt `1.6.1`.
  - `MD-Studio-v1.6.1-macos-intel.zip` — 21,176,343 bytes, sha256
    `7c9d6c60…9f72`, version.txt `1.6.1`.
  - `md_studio_rs-1.6.1-windows-x64.exe` — 40,312,993 bytes, sha256
    `03199a50…cbdf78`; rebuilt locally from tag, `--scan-cli` smoke OK.
  - `mdstudio-1.6.1-arm64-v8a-debug.apk` — 32,574,717 bytes, sha256
    `ac2e8757…d643`; manifest versionName `1.6.1` + `INTERNET`, glyph/ANR
    checks all pass (no AsyncImage/thumb_path/MEDIA_ICONS, zero missing
    glyphs), History + ScrollView + Sentry present, v2/v3 signers match
    committed keystore (`4e34b531…f96007`).
- On-device acceptance for N1/N2/N3 remains user-side.

### N5 — Optional, decide after N4

- Play Store listing: needs a real release keystore (separate from the
  debug one), versioned releases, and a privacy policy; only if the app
  goes beyond sideloading.
- Android rewrite evaluation: if Kivy keeps blocking progress (SAF picker,
  video thumbnails, HEIC thumbnails), scope a native or Flutter rewrite
  against the shared `core/` contract before committing to it.

## Phase B — Pure-Python MP4/MOV engine (implemented 2026-12-21)

New file `core/engines/python_engine.py` — `class PythonEngine(MetadataEngine)`,
registered as `"python"` / "Python (built-in)" in `core/engines/__init__.py`
(the Settings dropdown picks it up automatically; ExifTool stays the default).

- **Zero dependencies, zero executables.** Hand-rolled ISO-BMFF box walker;
  the engine source never references `subprocess` or an exiftool binary
  (enforced by the smoke suite).
- **In-place writes.** mvhd/tkhd/mdhd timestamps are fixed-size header
  fields, so a write patches 4 or 8 bytes at a known offset and never
  rewrites the media payload — verified on a 12.7 GB MP4 fixture: file size
  unchanged, exactly 16 bytes differ (mvhd create+modify, both mdhd
  creates). Handles 32-bit, 64-bit extended (length==1) and open-ended
  (length==0) box sizes; large payloads are skipped by seeking.
- **Tag mapping pinned empirically** against ExifTool 13.64/13.69 on a real
  12.7 GB MP4: ExifTool reports mvhd as QuickTime CreateDate/ModifyDate and
  mdhd as MediaCreateDate/MediaModifyDate; writing CreateDate/ModifyDate/
  DateTimeOriginal through ExifTool lands in XMP and leaves mvhd stale, so
  this engine writes the container itself (CreateDate→mvhd.creation_time,
  ModifyDate→mvhd.modification_time, Media*→every mdhd, Track*→tkhd).
  DateTimeOriginal has no native home in the MP4 family; the engine reports
  and writes it as an alias of the movie creation date, keeping verification
  self-consistent. Stored values are seconds since 1904-01-01 carrying the
  wall clock as given — read-back reproduces the same string, matching how
  ExifTool stores mdhd dates.
- **`execute_command` is the native write path**: parses the same
  `-DEST<SOURCE` args the processor builds (plus `-DEST=VALUE`), tolerates
  `-overwrite_original`, and honours `-P` by restoring the file mtime after
  patching. ExifTool exit-code semantics: warnings alone exit 0; only real
  errors fail the run. Unsupported formats (e.g. .mkv) return honest errors;
  reads return `{}`.
- **`check_for_update` reports up to date** (the engine ships with the app,
  no upstream), so the header badge stays green instead of "Update check
  failed"; the base `update_executable` default applies.
- **Verified:** 46-check smoke suite (registration, cross-engine read
  equality on the real MP4, in-place write round-trips on v0 and v1 boxes,
  `-P` preservation, BatchProcessor completed+verified with byte-identical
  .bak backup, rerun idempotence, error paths, settings persistence, live
  engine switching in the UI) + C/C3/C5 regression suites, zero callback
  errors. Known benign difference: on multi-track files ExifTool surfaces
  the second track's mdhd as MediaCreateDate, this engine reports the first
  (values can differ by ~1 s); both are true container values.

## macOS port (implemented 2026-12-21)

The app now builds and runs on macOS; releases ship Mac `.app` zips built by
CI (Preetthee decision: CI builds it, real-Mac verification is a one-time check).

- **`config.py` data dir is platform-aware.** Windows unchanged (project
  root in dev, exe dir when frozen). macOS: `~/Library/Application Support/
  MD Studio` so a frozen `.app` never writes inside its bundle. Other Unix:
  XDG-style `~/.config/md_studio` when frozen. `.gitattributes` pins `*.sh`
  to LF so bash scripts survive any checkout platform.
- **ExifTool engine is platform-aware.** Executable names use an
  `EXE_SUFFIX` (`.exe` only on Windows); discovery order unchanged
  (DATA_DIR override → bundled → PATH). `update_executable` dispatches:
  Windows keeps the portable zip install; macOS/Unix downloads the official
  `Image-ExifTool-<v>.tar.gz` from SourceForge (URL verified live), unpacks
  the full Perl layout into `DATA_DIR/tools/`, sets the exec bit, verifies,
  and switches. The built-in Python engine needs nothing on macOS — MP4/MOV
  fixes work with zero installs.
- **Window icon.** Windows keeps `iconbitmap(logo.ico)`; macOS uses
  `iconphoto` with the bundled `logo.png` (iconbitmap is Windows-only),
  with a held reference so Tk never garbage-collects the photo.
  `scripts/make_icns.py` builds `assets/icons/logo.icns` (PNG-compressed
  icp4/icp5/ic07/ic08/ic09 slots) for the PyInstaller `--icon` on Mac;
  PyInstaller ignores an unreadable icon rather than failing, so worst case
  is the default bundle icon.
- **Honest timestamps.** `FileCreateDate` source in the Python engine uses
  `st_birthtime` when available (real creation time on macOS) and falls
  back to `st_ctime` elsewhere.
- **CI.** `release.yml` gains a `macos-build` job (matrix: `macos-latest`
  arm64 + `macos-15-intel` x86_64 — macos-13 was retired Dec 2025). It
  waits for the Windows job to create the release, then runs
  `scripts/build_mac.sh` (PyInstaller onedir, no bundled ExifTool) and
  attaches `MD-Studio-<tag>-macos-arm64.zip` / `-intel.zip` via
  `gh release upload`. PyInstaller cannot cross-compile, hence two builds.
- **Verified on Windows:** config/engines/UI imports, all smoke suites
  (B 46, C 20, C3 31, C5 14) green, tarball download+unpack dry-run
  (1261 files, `exiftool` Perl script with correct shebang + exec bit),
  workflow YAML parses with the expected job shape.
- **Pending real-Mac checks:** first tag push exercises both CI jobs; then
  launch the `.app`, Gatekeeper right-click→Open once, engine switch, and
  the Google Photos display check on macOS.

## Phase D1 — JPEG support in the built-in engine (implemented 2026-12-21)

New file `core/engines/jpeg_exif.py` — pure-Python JPEG marker/TIFF reader
and writer, wired into `PythonEngine` (no new dependencies, no executables).

- **Tag mapping pinned from the ExifTool Perl source** (EXIF.pm) and
  confirmed empirically against ExifTool 13.64: IFD0 `0x0132` →
  ModifyDate, ExifIFD `0x9003` → DateTimeOriginal, ExifIFD `0x9004` →
  CreateDate; all writable ASCII (`YYYY:MM:DD HH:MM:SS`). ExifTool writes
  land in the EXIF group only (no XMP), so the engine writes EXIF only too.
- **Writing policy mirrors the MP4 philosophy.** When every target tag
  already exists with a ≥20-byte slot, the strings are patched in place:
  file size unchanged, only the date bytes differ. When a tag is missing or
  its slot is too short, the whole Exif segment is rebuilt once (entries
  copied, new entries inserted in sorted position, every offset recomputed,
  sub-IFD pointers and the thumbnail payload relocated). With no Exif
  segment at all, a minimal one is created. The compressed image payload is
  never touched.
- **Engine wiring:** `python_engine.py` keeps the `_MP4_EXTENSIONS` /
  `_JPEG_EXTENSIONS` split, dispatches reads to `jpeg_exif.read_jpeg_dates`,
  validates write destinations against `jpeg_exif.DATE_TAGS`, and the
  "Unsupported format" error lists JPEG alongside the video family. The
  existing `-P` mtime restore covers JPEG writes unchanged.
- **Bug found by the suite and fixed:** the rebuilt-IFD writer packed
  entries as `"HII"` (2-byte tag + 4-byte *type* + 4-byte count), making
  every entry 14 bytes while all offset arithmetic assumed the spec's
  12 bytes — pointers landed in the wrong places and both engines rejected
  the result ("Bad offset for IFD0 ModifyDate"). Fixed to `"HHI"`
  (tag 2, type 2, count 4) plus a separate 4-byte value field.
- **Known limitation (documented in the module):** deeper pointer chains
  inside vendor MakerNotes are copied byte-for-byte and keep their original
  relative offsets; only IFD0-level sub-IFD pointers and the thumbnail are
  relocated.
- **Verified:** 36-check D1 smoke suite — reads match ExifTool; in-place
  writes keep size and touch only date-slot bytes; rebuild-from-no-Exif and
  rebuild-from-Exif-without-dates both write all three tags and read back
  through *both* engines; unrelated Exif (Orientation) survives rebuilds;
  image payload still decodes (Pillow verify); literal assignments,
  ExifTool-written files readable by the engine, BatchProcessor
  completed+verified with `.bak` backup and rerun-skips, honest error paths
  — plus B/C/C3/C5 regression suites green, zero callback errors.

## Windows console-flash fix (implemented 2026-12-21)

Preetthee report: the installed app "kept opening and closing a cmd/terminal"
repeatedly while working, stealing focus from other tasks.

- **Root cause:** the app is built `--windowed` (no console), but
  `exiftool.exe` is a console-subsystem program — Windows allocates a fresh
  console window for every such child unless told otherwise. Every engine
  call flashed a terminal: startup probes (`_runs` per candidate), the
  header version badge (`get_version`), and one per file during scans and
  batches (`execute_command`).
- **Fix:** `_NO_WINDOW = subprocess.CREATE_NO_WINDOW if IS_WINDOWS else 0`
  applied to all three `subprocess.run` calls in `exiftool_engine.py`
  (Windows-only constant; harmless 0 elsewhere). No other spawners exist in
  the codebase (audited: no `os.system`/`Popen`/`startfile` anywhere).
- **Verified:** flag present (0x08000000), engine discovery/version/read
  unchanged (ExifTool 13.64), all smoke suites green. Visual confirmation
  happens on the next installed build.

## Phase D2 — HEIC support in the built-in engine (implemented 2026-12-22)

New files `core/engines/heic_exif.py` (ISO-BMFF/HEIF container reader and
writer) and `core/engines/tiff_core.py` (the TIFF machinery shared with the
D1 JPEG engine — `jpeg_exif.py` re-exports the shared names so the D1 suite
keeps passing). Wired into `PythonEngine`; zero new dependencies, no
executables, and the engine never shells out to ExifTool.

- **Tag mapping pinned from the ExifTool Perl source** (QuickTime.pm —
  ExifTool has no HEIF.pm; it processes HEIC items inside QuickTime.pm):
  the Exif item is the one whose infe type is `"Exif"`; its payload is a
  standard Exif TIFF, so the same tags apply as JPEG (IFD0 `0x0132` →
  ModifyDate, ExifIFD `0x9003` → DateTimeOriginal, `0x9004` → CreateDate).
  Payload prefix handling mirrors QuickTime.pm's extraction branches in
  order: raw TIFF magic, `"Exif\0\0"` header, or a 4-byte big-endian length
  prefix n (skip 4+n — the Android camera variant). Re-implemented from the
  Perl source, not copied (Artistic/GPL).
- **Write strategy.** When every target already exists with a NUL-terminated
  ≥20-byte slot, values are patched in place with r+b (file size unchanged).
  Otherwise the Exif item's payload is rebuilt once: shrink/equal rewrites
  happen in place (the extent length field shrinks, leftover bytes become
  harmless dead space); grow inserts the overflow at the extent end, grows
  every box whose content region holds the insertion (both boundaries
  inclusive — an insertion at a box's very end must be absorbed, otherwise
  the overflow becomes dead space between boxes and desynchronises box
  walkers; the android-style layout has the extent end exactly at the mdat
  end), and bumps every stored extent offset that moved. With no Exif item
  at all, a minimal one is created: infe v2 + iloc entry (matching version
  and field widths) + the canonical payload (4-byte length 6 + `Exif\0\0` +
  minimal TIFF) appended at EOF, with iinf/iloc/meta sizes, entry counts and
  existing offsets adjusted.
- **Honesty rules:** `data_ref != 0` → reads `{}` / write error "not stored
  in this file"; construction method > 1 → unsupported; missing meta/iinf/
  iloc → "Cannot parse the HEIF container"; multiple non-patchable extents →
  error; unparseable payload → "Cannot parse the Exif item".
- **Capabilities:** `.heic`/`.heif` mark MediaCreateDate unwritable (no home
  in HEIF), so batches drop it with an honest skip note like PNG/JPEG.
- **Bugs found by the suite and fixed during D2:** `_bump_box_size` wrote
  the new size at `pos+4`, but the size field is the first 4 bytes of every
  box (the 64-bit form keeps the marker there and carries the real size at
  pos+8) — every grow/create box bump landed on the type field; grow-path
  containment was strict, leaving the android-style boundary case broken;
  the create path bumped iinf/iloc/meta at pre-insertion positions instead
  of through `shifted()`.
- **Verified:** 68-check D2 smoke suite — engine reads match ExifTool on a
  real Android HEIC; in-place writes keep size and `-P` mtime; rewrite path
  on two real fixtures; grow verified on all three containment layouts
  (mdat boundary / inner / idat with second-item offset bump) with top-level
  box-walk tiling and exactly +3 bytes; create verified on iloc v1 (mdat)
  and v2 (idat, infe v3) layouts; rerun idempotence everywhere; BatchProcessor
  completed+verified with byte-identical `.bak` and rerun-skips; honest error
  paths — plus B (46), C (20), C3 (31), C5 (14) and D1 (36) regressions
  green, zero callback errors.

## Phase E — RAM and responsiveness pass (implemented 2026-12-22)

Bug hunt plus optimization after v1.3.0, targeting large folders and long
batches:

- **Folder selection no longer freezes the UI.** `FileBrowser.load_folder`
  ran `scan_directory` on the UI thread; a folder with thousands of entries
  (especially with "Include subfolders") blocked the window until the walk
  finished. The scan now runs on a worker thread and results are drained by
  `_poll_scan` through a queue, with a `_scan_generation` counter so rapid
  Browse/toggle clicks drop stale results. The folder label shows
  "Scanning …" while the worker runs.
- **Scanner rewritten on `os.scandir`** (`core/scanner.py`): the extension
  filter runs on entry names before any syscall (the directory check stays
  ahead of it so recursion never depends on a directory carrying a media
  extension); every matched file takes exactly one `stat()` — DirEntry
  caches it on Windows — instead of the old `is_file()` + `Path.stat()`
  pair on every entry. 30,000 entries across 12 subfolders (18,000 media)
  scan in ~0.12 s. `filter_media_files` / `get_file_information` unchanged.
- **Batch metadata pre-reads are batched per engine call.**
  `MetadataEngine.read_metadata_json_many` (default: loop) lets CLI engines
  read many files in one invocation. `ExifToolEngine` overrides it: chunks
  of 25 files go through a single `exiftool -json` call, results matched
  back by `SourceFile` (normcase), warnings do not defeat parsing (ExifTool
  exits 1 on mere warnings but still prints JSON), and anything missing or
  unparseable falls back to a per-file read. `BatchProcessor.run` pre-reads
  in chunks of 25 and passes metadata into `process_file(file_info, meta=…)`;
  cancellation/pause still evaluate per file. Measured on 60 files: 63
  subprocess spawns instead of 120 (~2× fewer), identical results.
- **Monitor activity log is bounded.** The Tk text widget kept every line of
  every batch in RAM; past 4,000 lines the oldest are trimmed to 2,000
  (colors of scrolled-away history may shift — cosmetic only).
- **Verified:** B (46), C (20), C3 (31), C5 (14), D1 (36), D2 (68), launch
  smoke all green; batch-vs-single read equivalence checked on 30 files;
  scanner shape checks (sorted, typed, real paths, media-only kinds).

## Phase F — Android port (implemented 2026-12-22)

Kivy port of the core flow, packaged as a sideload APK. Decision record:
neither python-for-android nor Chaquopy ships a Tk/tkinter recipe, so the
CustomTkinter UI cannot ride into an APK unchanged; the architecture pays
off because all of `core/` is UI-free and reused untouched. Scope chosen
with Preetthee: **core flow only** (pick folder → review dates → batch-fix),
Kivy route, built-in engine as the Android default.

- **Platform seam:** `config.IS_ANDROID` (p4a sets `ANDROID_ARGUMENT` on
  every launch). `core.engines.DEFAULT_ENGINE` picks the built-in engine on
  Android (no Perl/ExifTool binary in an APK) and ExifTool elsewhere;
  `create_engine(None)` selects it, and `utils.settings` defaults follow.
  A stale ExifTool preference on a phone falls back to built-in at startup
  when the engine reports unavailable.
- **Entry dispatch:** `main.py` runs `androidui.app.run_android()` on
  Android, the CustomTkinter `MainWindow` everywhere else. One repo, one
  source tree, two UI layers.
- **`androidui/flow.py`** — pure logic, no Kivy: `list_subfolders`,
  `parent_folder`, and `load_folder` (core.scanner scan + engine batch-read
  in chunks of 25 + core.metadata mismatch comparison → `FileRow`s with
  embedded date, mismatch flag, selection state). Runs on any platform.
- **`androidui/app.py`** — Kivy UI: All-files-access permission gate
  (MANAGE_EXTERNAL_STORAGE via settings intent on API 30+), in-app folder
  navigator over shared storage (no SAF needed — keeps pathlib working),
  file list with filesystem-vs-embedded dates and mismatch highlighting,
  recursive/backup toggles, and batch fixing through the existing
  `BatchProcessor` (worker thread, events queue polled by `Clock`, cancel
  at file boundaries, history recorded via `utils.logger`). Hardware Back
  navigates Files → picker before exiting.
- **Packaging:** `buildozer.spec` at the repo root bundles only `main.py`,
  `config.py`, `core/`, `utils/`, `androidui/` (ui/, tools/, assets/
  excluded). python-for-android pinned to tag v2026.05.09; API 34 target,
  min API 24, arm64-v8a only (keeps CI time sane for a personal app).
  Portrait orientation; Charcoal & Amber palette carried into the Kivy
  widgets via `config.PALETTE`.
- **CI:** `.github/workflows/android.yml` builds a debug APK on every
  published release (ubuntu runner, buildozer, version rewritten from the
  tag) and uploads it as an extra release asset beside the desktop
  installers.
- **Verified:** Android flow smoke (23 checks: navigation helpers, mismatch
  detection on a real JPEG + real HEIC, batch fix + backup + rerun-skip,
  platform engine defaults in a simulated-Android subprocess) and Android
  UI import smoke (9 checks, stubbed Kivy — no cp315 wheels exist yet, so
  the real UI is validated by the CI APK build). Desktop regression: launch
  smoke + B suite (46) green after the shared-code changes.

## Phase G — PNG support in the built-in engine (implemented 2026-12-23, ships as v1.4.0)

Pure-Python PNG date support, verified against the ExifTool 13.64 oracle
through seven probe rounds before any code was written.

- **New `core/engines/png_exif.py`** — mirrors ExifTool's PNG write
  routing (PNG.pm/WritePNG.pl, probes 1–7): `ModifyDate` → `tIME` chunk,
  `CreateDate` → `tEXt` keyword `create-date` (ISO-8601 with the local
  offset), `DateTimeOriginal` → `eXIf` chunk carrying the raw TIFF
  (payload-agnostic machinery reused from `tiff_core`). Existing target
  chunks are replaced in place — an eXIf chunk with room is patched
  byte-for-byte at the same size, like ExifTool — and missing chunks are
  inserted before the first IDAT/JDAT/JDAA. IDAT payloads are copied
  untouched, so the picture bytes never change.
- **Read priority matches ExifTool:** `tIME` beats the eXIf IFD0
  ModifyDate; the `tEXt` create-date beats the eXIf CreateDate; the last
  chunk wins among duplicates; an `Exif\0\0` prefix on an existing eXIf is
  tolerated and stripped (as ExifTool does).
- **Wire-in:** `python_engine` routes `.png` through it; `capabilities.py`
  already drops MediaCreateDate for PNG (ExifTool silently drops it too —
  confirmed by probe), and the engine rejects it honestly.
- **Verified:** a 37-check smoke suite against the ExifTool CLI — per-tag
  routing, chunk placement, IDAT byte-identity, Pillow decode, rewrite
  without duplication, in-place eXIf patching, read priority, honest
  errors, and a BatchProcessor end-to-end run with backups. Full desktop
  regression (B/C/C3/C5/D1/D2) and Android smokes re-run green.

### Preetthee-reported fixes from the same session (all in v1.4.0)

- **FileCreateDate (filesystem) source option** — the Metadata Editor
  dropdown and the Android app can now copy from the file *creation* time,
  not just the modify time. `core.scanner.FileInfo` captures
  `file_create_date` (st_birthtime where the platform provides it, else
  st_ctime); `core.processor` special-cases the new source label so it
  resolves from the filesystem, never from embedded tags; both engines
  already accepted `-Tag<FileCreateDate`. The metadata preview shows
  **File Created** beside File Modified.
- **Restore-backup action** — `core.processor.find_backups` /
  `restore_backups` locate `X.bak` siblings of media files (ignoring
  unrelated `.bak` files) and copy them back over their originals,
  recreating missing originals. The Metadata Editor page gains a
  **Restore backups** button: confirm dialog, count report, then one
  prompt asking whether to delete the `.bak` files (kept by default so
  restores stay repeatable).
- **DATA_DIR fallback for installed Windows builds** — an exe under
  Program Files cannot write `settings.json`/`logs/` without elevation,
  so the installed app silently ran on defaults every launch.
  `config._data_dir` now write-probes the exe directory and falls back to
  `%LOCALAPPDATA%\MD Studio` when it is not writable.
- **Screenshot investigation outcome** — all processed screenshots matched
  their filesystem times exactly; the "wrong" December dates came from the
  filesystem itself (OneDrive sync/copy rewrites times) before MD Studio
  ran. Accepted as faithful behaviour, no code change.

## Phase C — UX and performance overhaul (Preetthee feedback 2026-12-20)

Phase C implementation notes (C1–C3, implemented and verified):

- C1 (commit `538c7b9`): Monitor backup checkbox synced live with Settings;
  window icon via `iconbitmap(APP_DIR/assets/icons/logo.ico)`; in-app
  ExifTool update — `update_executable()` downloads the SourceForge
  `exiftool-<version>_64.zip`, installs the full portable layout into
  `DATA_DIR/tools/` (launcher renamed `exiftool.exe` + `exiftool_files/`),
  verifies it runs, and switches the engine live; header Update button
  appears only when outdated. DATA_DIR override wins on future startups.
- C2 (commit `538c7b9`): virtualized file list — visible rows + overscan
  only, fixed ROW_HEIGHT on a canvas window; selection state independent
  of row widgets; Modified-date column added; header column order fixed
  to match rows (Name … Modified Size).
- C3: the Metadata Viewer page is merged into the Explorer (page removed
  from `NAV_ITEMS`; the metadata preview stays under the file list; the
  Settings shortcut is derived from `len(NAV_ITEMS)` instead of hardcoded).
  List/Grid toggle in the list-card header; grid tiles are virtualized on
  the same canvas pattern (fixed tile size, columns from canvas width);
  thumbnails for images via Pillow on one worker thread, cached by
  (path, mtime) with a 200-entry cap; unsupported formats (HEIC) and
  videos keep the kind icon. `explorer_view` setting persists the choice.
  Verified: 29 automated checks (viewer removal, Ctrl+6 binding, settings
  validation/fallback, grid virtualization 30/300 tiles, thumbnails
  generated and applied, selection survives re-render and mode switches,
  scroll re-render, resize, empty folder) + C1/C2 regression suite, zero
  callback errors.
- C4: Preetthee-approved "Charcoal & Amber" palette (DaVinci-style) replaces the
  blue theme in `config.py` — neutral charcoal greys, amber accent. New
  `accent_hover` and `on_accent` palette keys replace hardcoded hover blues
  and white-on-accent text (monitor Start, Explorer Browse, header Update
  button, logo fallback); Explorer scrollbar picks up palette colors instead
  of CTk's default blue. Light theme re-tuned to matching warm neutrals with
  the same semantic roles. Three exact-hex mockups were rendered and shown
  before committing.

Preetthee-reported issues, prioritized by impact:

### C1 — Quick UX wins (P1, do first)

1. **Backup checkbox on the Monitor page** (feedback 1): the setting exists
   in Settings, but users deciding mid-batch should see it where the batch is
   configured. Add a "Create .bak backup" checkbox to the Monitor config card,
   initialized from and saved to the same `backup_before_write` setting, and
   keep the Settings-page checkbox in sync live (both write the setting; each
   panel updates the other's checkbox).
2. **App icon** (feedback 3): the title-bar/taskbar icon is CustomTkinter's
   default. Set `iconbitmap(assets/icons/logo.ico)` on the main window
   (bundled path via `config.APP_DIR`, so it works frozen too).
3. **In-app ExifTool update** (feedback 8): the badge reports an available
   update but there is no way to apply it. Add an engine-level
   `update_executable()` (base-class default: "no in-app update"), implemented
   for ExifTool by downloading the official Windows binary
   (`exiftool(-k).exe`) into `DATA_DIR/tools/` (writable even when frozen),
   verifying it runs, and switching to it live. The header gains an "Update"
   button that appears only when an update is available; the engine startup
   prefers `DATA_DIR/tools/exiftool.exe` over the bundled copy.

### C2 — Explorer performance (P1)

Feedback 2: UI glitches and lags with many files (worse on maximize/minimize;
fine with no folder selected). Root cause: one heavy CTkFrame row with 3 bound
widgets per file, all created eagerly; hundreds of rows make every resize
expensive and CTk's scaling re-renders all of them. Fix:

- Virtualized list: only visible rows (+ overscan) exist as widgets; scrolling
  and resizing re-render just the visible slice.
- Fixed row height, rows placed on a canvas window; scroll region sized to
  `n * ROW_HEIGHT`.
- Selection state kept independently of row widgets so highlight survives
  re-render.

### C3 — Explorer info density + viewer merge (P2)

- Feedback 5: rows should show more without widening the window. C2 adds the
  **Modified** date column (from `FileInfo.file_modify_date`); C3 adds a
  **List/Grid (tile) view toggle** inspired by file managers: grid tiles with
  thumbnail-less icon + name + size + date, virtualized the same way.
- Feedback 4 ("is the Metadata Viewer needed?"): recommendation — yes, merge.
  The Explorer already carries a compact metadata preview under the list; the
  separate Viewer page is redundant navigation. C3 removes the Viewer page
  from the sidebar and keeps the full comparison inside the Explorer's preview
  area (mismatch highlighting stays).

### C4 — Color scheme (P3)

Feedback 6: research and pick a more appealing palette for a media tool.
Candidates to evaluate against the existing roles (bg/sidebar/card/border/
accent/text/status): neutral charcoal + amber accent (DaVinci-style editing
suites), deep slate + teal (Lightroom-style), or warm dark + gold (photo
libraries). Decide in-app with the theme system (add a third palette option or
replace DARK_PALETTE after review).

### C5 — Dashboard (P3)

Feedback 7: the Dashboard page is a placeholder. Build it: engine status card,
files-detected/last-batch stats from history, quick actions (open Explorer,
start a batch with current defaults), recent activity list.

### Sequencing

C1 → C2 (this pass) → user review → C3 → C4 → C5 → then **Phase B**
(pure-Python engine, MP4/MOV first) as originally planned.

Release automation notes (implemented):
- Dual release artifacts: the Release workflow now attaches a portable ZIP
  (`MD-Studio-<tag>-windows-portable.zip`) and an Inno Setup installer
  (`MD-Studio-Setup-<tag>.exe`). Installer script: `scripts/installer/setup.iss`
  (version injected via /DMyAppVersion from the tag; installs to Program
  Files, Start Menu shortcut, optional desktop icon, uninstaller; MIT
  license shown during setup). `assets/icons/logo.ico` generated from
  logo.png and used for the exe icon and installer icon; workflow installs
  Inno Setup via choco if the runner lacks it. Locally verified: build with
  icon, ISCC compile, silent install + app launch + uninstall.
- `.github/workflows/release.yml`: on `v*` tag push, builds the exe on a
  GitHub windows-latest runner, zips `dist/MD Studio`, and publishes the
  GitHub Release via `gh release create --generate-notes`. Pushing a tag is
  all the user does; the release is fully automated.
- `scripts/build_exe.ps1`: uses the project venv when present, otherwise
  plain `python` on PATH (so CI without a venv works).
- `README.md`: "Cutting a release" section documenting the tag-push flow
  and the user-side download/extract instructions.
- Verified: local build with the modified script produces a working
  `dist\MD Studio\MD Studio.exe` (smoke-tested, launches).

Publication polish notes (implemented):
- `README.md`: project story, features, batch workflow, format/writability
  table, run + build instructions, engine design, settings reference,
  layout, and credits (ExifTool by Phil Harvey, CustomTkinter, Pillow,
  PyInstaller, Python).
- `GOOGLE_PHOTOS_GUIDE.md`: step-by-step user guide for the original
  problem — why Photos shows the upload time, the exact Monitor selection
  that reproduces the original exiftool command, backup/restore, re-upload
  advice for already-uploaded items, and "looks like a bug but isn't" notes.
- `LICENSE`: MIT. `.gitignore` extended with `*.bak`; stale `MetaStudio.spec`
  removed (regenerated by the build script as `MD Studio.spec`).
- Option A accepted for PNG `MediaCreateDate`: honest skip note stays;
  no format-level change (PNG/JPEG have no field for the tag).

Phase A follow-up notes (implemented, verified) — PNG/MediaCreateDate:
- Root cause of the all-PNG "verification failed: MediaCreateDate" batch:
  the PNG/JPEG containers have no home for MediaCreateDate (a QuickTime-
  family tag). ExifTool exits 0 without writing it, so re-read verification
  correctly reported a mismatch — every PNG failed, by design of the check,
  not at random. Verified empirically on real files (exiftool 13.64).
- `core/capabilities.py`: per-format writability table (`UNWRITABLE_TAGS`,
  `writable_timestamp_tags`, `format_label`). PNG/JPEG/JPEG drop
  MediaCreateDate; unknown formats stay fully writable so nothing
  regresses. Format facts, engine-independent.
- `BatchProcessor.process_file` now filters destinations per file before
  planning: unsupported tags are dropped, never planned, backed up for, or
  verified; the result message reports them honestly ("... verified.
  MediaCreateDate not writable in PNG."). If no destination is writable at
  all, the file is SKIPPED without touching it (no backup either).
- Editor: destination checkboxes for unsupported tags are greyed out and
  unchecked when a file is selected (`dest_checks` map), per the deferred
  editor decision; re-enabled when a format that supports them is selected.
- Verified: 18 automated checks (table facts, real PNG + JPEG batches with
  all four destinations -> COMPLETED with skip note, repeat-run skips,
  unsupported-only skip with no backup, editor greying) + launch smoke.

Phase A notes (implemented, verified):
- `core/engines/`: the engine seam. `base.py` defines the `MetadataEngine`
  interface and `ExecResult`; `exiftool_engine.py` holds the ExifTool logic
  moved verbatim from `core/exiftool.py` (now deleted) as `ExifToolEngine`;
  `__init__.py` exposes `create_engine(name)`, `ENGINE_NAMES`, and
  `ENGINE_LABELS` — the single factory the UI uses.
- Engine injection everywhere: `core/metadata.py`, `core/processor.py`,
  `core/verifier.py`, and all panels now receive engine instances and use
  only the interface. ExifTool remains the default engine; behaviour is
  unchanged.
- Backup-before-write: `BatchProcessor` makes a one-time `.bak` copy beside
  the original (via `copy2`) before the first modification of a file; an
  existing backup is never overwritten. Controlled by the
  `backup_before_write` setting (on by default). Backup failure fails that
  file with a clear message.
- Settings: new `metadata_engine` and `backup_before_write` keys with
  validation and default fallback; Settings page gains an engine dropdown
  and backup checkbox. Switching the engine swaps it live and rebuilds the
  UI (`MainWindow._apply_engine_change`).
- Rename: "MetaStudio" → "MD Studio" — `config.APP_NAME` (window title),
  `scripts/build_exe.ps1` (`dist\MD Studio\MD Studio.exe`), history-report
  header. The ExifTool badge and update button stay and now display the
  selected engine's label; the update check goes through the engine.
- Verified: 27 automated checks (factory + interface, unknown-engine guard,
  real-file reads, settings round-trip and corrupt-value fallback, backup
  created / not overwritten / skipped when disabled / skipped on no-change,
  window title, engine-change wiring) plus a live launch smoke test with
  zero callback errors.

Phase 8 notes (implemented, verified):
- `config.py`: dual palettes (`DARK_PALETTE`/`LIGHT_PALETTE`) with
  `apply_theme()` mutating the shared `PALETTE` dict in place; PyInstaller-
  aware `APP_DIR` (bundled resources) and `DATA_DIR` (user data next to the
  exe when frozen).
- `utils/settings.py`: persistent `settings.json` (appearance theme,
  recursive-scan default); corrupt/missing files fall back to defaults.
- `ui/settings_panel.py`: Settings page with theme dropdown and recursive
  default checkbox; changes save immediately and apply live.
- Theme switching rebuilds the whole UI (`MainWindow._rebuild_ui`) so every
  widget picks up the new palette; icon cache is interpreter-aware
  (`utils/icons.py`: `bind_tk`/`unbind_tk`, `_BoundCTkImage`) fixing
  "image ... does not exist" across windows/rebuilds.
- Keyboard shortcuts: Ctrl+1..N switch pages, Ctrl+R checks for updates.
- Global error hook: `report_callback_exception` logs full tracebacks to
  `logs/metastudio.log` and shows a short message in the status bar.
- `scripts/build_exe.ps1`: PyInstaller onedir build bundling `assets/` and
  `tools/`; verified — `dist\MetaStudio\MetaStudio.exe` launches and writes
  its log next to the exe.
- Verified: settings persistence + corrupt-file recovery, palette switching,
  theme switch rebuild, settings survive restart, keyboard shortcuts, error
  hook, frozen exe launch — zero callback errors.

Phase 7 notes (implemented, verified):
- `core/verifier.py`: `verify_file` re-reads after write and compares each
  destination against its expected new value (rounding-tolerant);
  `compare_before_after` diffs two normalized timestamp dicts.
- Batch engine verifies every successful write by default; mismatched tags
  turn the file result into FAILED with the offending tag names.
- `utils/logger.py`: rotating app log under `logs/`, persistent job history
  (`logs/history.json`, capped at 100 jobs, gitignored), and plain-text
  report export. All history functions degrade gracefully on IO errors.
- `ui/history_panel.py`: job list (newest first) with state, source ->
  destinations, counts, elapsed, and file names; Refresh / Export report /
  Clear controls.
- Finished batches are recorded automatically via MonitorPanel's
  `on_job_finished` callback; an open History page refreshes live.
- Verified: verification messages on real writes, mismatch detection,
  before/after comparison, history round-trip + export, full UI flow
  (batch -> history recording -> History page display) with zero callback
  errors.

Phase 6 notes (implemented, verified):
- `core/processor.py`: `BatchJob`/`FileResult`/`BatchProcessor` — worker-thread
  execution with pause/cancel honoured only at file boundaries (never
  mid-write), progress events via `queue.Queue`, per-file fresh reads,
  skip-on-no-change, summary with counts + elapsed.
- `ui/monitor_panel.py`: job controls (source dropdown + destination
  checkboxes, defaults reproduce the original `-AllDates<FileModifyDate`
  workflow), progress bar, completed/failed/skipped counters, elapsed
  timer, colour-coded activity log, Pause/Resume and Cancel.
- File list retained on `FileBrowser.files` for the batch input.
- **ExifTool copy syntax correction** (caught by write-verification tests):
  `-A<B` sets A (left) from B (right), so the plan emits
  `-DateTimeOriginal<FileModifyDate`, not the reverse. Editor preview
  updated automatically.
- `-P` added so processing preserves the file modification time — repeat
  runs are true no-ops (without it, every write drifts the source date).
- Date comparisons tolerate exiftool's sub-second rounding vs filesystem
  truncation (≤1s), preventing pointless rewrites.
- Known format limitation: `MediaCreateDate` is not writable on PNG
  (QuickTime-family tag); exiftool exits 0 without applying it. MP4s
  accept all four fields. Verification (M7) will surface this per file.
- Verified: write verification against copies, idempotent second run
  (skips), cancel-before-start, pause-at-boundary + resume, event sequence,
  full UI flow (start → completion → cancel) with zero callback errors.

Phase 5 notes (implemented, verified):
- `core/processor.py`: `FilePlan`/`PlannedChange`, `build_plan`,
  `build_exiftool_args` (UI source labels mapped to bare exiftool tags),
  `execute_dry_run` (fresh read, never writes).
- `ui/editor_panel.py`: source dropdown (filesystem timestamp + embedded
  fields present in the file), destination checkboxes for the four canonical
  fields, live old -> new preview with the exact exiftool command, Validate
  and Dry run buttons with issue reporting.
- Editor loads automatically when a file is selected.
- Verified: plan correctness, no-op and missing-destination detection,
  dry run leaves file mtime unchanged, full UI flow with zero callback errors.

Implementation notes (Phases 1–4, verified with smoke tests):

- ExifTool 13.64 detected via bundled `tools/exiftool.exe`.
- Verified against a real 11.8 GB MP4: embedded `CreateDate`/`ModifyDate`/
  `MediaCreateDate` read correctly and flagged as mismatching the filesystem
  date; PNG screenshots without dates render placeholders without errors.
- All 7 pages switch; update check still runs off the UI thread.
- `read_metadata_json` uses plain `-json` (flat output); `get_timestamp_fields`
  tolerates both flat and grouped structures.

Run command for testing between phases:

```
.venv\Scripts\python.exe main.py
```

---

## Phase 1 — App shell (ASSIGNED)

**Objective:** Restructure the window to match the mockup: header with
status badge, left sidebar navigation, switchable content pages, bottom
status bar. No real functionality yet — all pages except later ones are
placeholders.

### New file: `config.py`

Single source of truth for colors and file types so the UI never hardcodes
them.

- `APP_NAME = "MetaStudio"`
- `PALETTE` dict with keys: `bg`, `sidebar`, `card`, `border`, `accent`,
  `text`, `text_muted`, `green`, `yellow`, `red` (dark navy theme matching
  the mockup).
- `NAV_ITEMS`: list of `(key, label)` pairs — `dashboard`, `explorer`,
  `viewer`, `editor`, `monitor`, `history`.
- `SUPPORTED_EXTENSIONS`: set of image/video extensions (`.jpg`, `.jpeg`,
  `.png`, `.heic`, `.bmp`, `.tif`, `.tiff`, `.webp`, `.mp4`, `.mov`,
  `.mkv`, `.avi`, `.m4v`, `.mts`, `.3gp`, ...).

### New file: `ui/sidebar.py` — `class Sidebar(ctk.CTkFrame)`

- `__init__(self, parent, on_navigate)`
  - Builds a `WORKSPACE` label, one nav button per entry of `NAV_ITEMS`,
    and a Settings button packed at the **bottom** (`side="bottom"`).
  - Stores `self.on_navigate` callback and `self.buttons` dict keyed by nav
    key. The sidebar must know nothing about pages — it only reports clicks.
- `_on_click(self, key)` — highlight the pressed button (accent), reset the
  others, then call `self.on_navigate(key)`.
- `_select(self, key)` — programmatic selection so the main window can
  default to File Explorer at startup.

### Rework `ui/main_window.py`

Keep the existing `ExifTool` wiring and update-check worker/queue pattern.
Split `build_ui()` into small builders:

- `create_layout()` — calls `build_header()`, `build_sidebar()`,
  `build_pages()`, `build_status_bar()`, then `show_page("explorer")`.
- `build_header()` — title label on the left; move the existing ExifTool
  status label and update (↑) button here, restyled as a badge using
  `PALETTE` colors. `check_exiftool()` / `check_for_updates()` keep working,
  writing to the new status widget.
- `build_pages()` — `self.pages: dict[str, ctk.CTkFrame]`, one frame per nav
  key, each containing a title label placeholder. Frames are created but not
  packed.
- `build_status_bar()` — thin bottom bar: status label ("Ready") on the
  left, "N files detected" label on the right.
- `show_page(key)` — `pack_forget()` every page frame, then `pack()` the
  selected one into `self.content`; call `self.sidebar._select(key)`.
- `show_status(message, color=None)` — updates the bottom-bar left label.

### Design rules for this phase

1. Build sidebar/content frames **before** wiring buttons that reference
   them, to avoid `AttributeError` at startup.
2. Page switching via `pack_forget()`/`pack()` over `self.pages` — simple
   and sufficient; do not grid-stack.
3. Dependency direction: `main_window → sidebar`. Never the reverse.
4. Colors only from `config.PALETTE` — no inline hex strings in UI code.

### Acceptance criteria

- [ ] Window opens with sidebar; File Explorer pre-selected and highlighted.
- [ ] Header badge shows the real ExifTool status (green/red, version).
- [ ] Clicking any nav item swaps the page frame and moves the highlight.
- [ ] Bottom bar shows "Ready"; status color changes correctly on ExifTool
      failure.
- [ ] Update check (↑) still runs off the UI thread and updates the badge.
- [ ] No hex color literals or extension lists outside `config.py`.

---

## Phase 2 — File Explorer core (M3)

**Objective:** Folder selection, recursive/non-recursive scanning, media
filtering, file list with icons/sizes, click-to-select, status-bar wiring.
Matches the mockup's File Explorer page (folder card, FILE NAME / SIZE list).

### `config.py` additions

- `MEDIA_ICONS` mapping: extension category → Unicode glyph
  (video 🎬, image 🖼, other 📄).
- `SCAN_RECURSIVE_DEFAULT = False`.

### New file: `core/scanner.py`

- `@dataclass FileInfo` — `path: Path`, `name`, `size_bytes: int`,
  `file_modify_date: datetime`, `extension: str`, `kind: str`
  (`"image"`/`"video"`).
- `scan_directory(path: str | Path, recursive: bool = False) -> list[FileInfo]`
  - Walks the directory (`Path.iterdir` or `Path.rglob` when recursive).
  - Filters via `config.SUPPORTED_EXTENSIONS` (case-insensitive).
  - Skips unreadable entries gracefully (try/except per entry, no crash).
  - Returns a list sorted by name.
- `get_file_information(path) -> FileInfo | None` — single-file variant.
- `filter_media_files(paths) -> list[FileInfo]` — reuse the extension
  filter; keep this as the single filtering function used by both scan and
  single-file paths.

### New file: `ui/file_browser.py` — `class FileBrowser(ctk.CTkFrame)`

- `__init__(self, parent, on_file_selected=None)` — builds:
  - **Folder card**: path label + `Browse` button (`filedialog.askdirectory`),
    plus a recursive-scan checkbox.
  - **File list card**: `FILE NAME / SIZE` column header, then a scrollable
    frame of rows (icon glyph + name + formatted size). Row click →
    highlight selected row (accent border/background) and invoke
    `on_file_selected(file_info)`.
- `load_folder(path: str)` — calls `scanner.scan_directory`, populates
  rows, updates "N files detected" via a callback.
- `_format_size(n_bytes) -> str` — human-readable (KB/MB/GB).
- Row implementation hint: one `ctk.CTkFrame` row containing three labels;
  bind click on the row **and** its children (`lambda e, f=info: ...`) since
  child widgets swallow clicks otherwise.

### `ui/main_window.py` changes

- Replace the Explorer placeholder with a `FileBrowser` instance; pass
  `on_file_selected` (Phase 4 will consume it; for now store
  `self.selected_file` and update the status bar).

### Acceptance criteria

- [ ] Browse opens a dialog; selecting a folder lists its media files with
      icons and human-readable sizes.
- [ ] Recursive checkbox re-scans including subfolders.
- [ ] Clicking a row highlights it and the bottom bar shows the file count.
- [ ] Empty folder shows "No media files" instead of an error.
- [ ] Scanning a large folder does not block the UI long enough to feel
      frozen (scan itself may be synchronous at this stage; note if it is).

---

## Phase 3 — Metadata engine (M2 completion + M4 core)

**Objective:** Reliable ExifTool command execution and metadata reading, so
the UI can display embedded timestamps alongside filesystem timestamps.

### `core/exiftool.py` additions

- `execute_command(self, args: list[str], timeout: int = 30) -> ExecResult`
  - `ExecResult` dataclass: `returncode`, `stdout`, `stderr`, `ok`.
  - Runs `[self.executable] + args` via `subprocess.run`, captures all
    three streams, handles `FileNotFoundError` and `TimeoutExpired`.
  - This is the foundation every later milestone builds on. Persistent
    `-stay_open` mode is deferred until a measured need (M6).
- `read_metadata_json(self, path) -> dict` — calls `execute_command` with
  `["-JSON", "-G", "-G1", str(path)]`, parses JSON, returns
  `{}` on failure (never raises into the UI).

### New file: `core/metadata.py`

- `read_metadata(path) -> dict` — thin wrapper over `ExifTool.read_metadata_json`
  (constructor-injected so tests can stub it).
- `get_timestamp_fields(meta: dict) -> dict` — normalized view with fixed
  keys: `DateTimeOriginal`, `CreateDate`, `ModifyDate`, `MediaCreateDate`.
  Because of `-G` output, search **all tag groups** (EXIF, QuickTime, XMP,
  AVC…) and prefer the first non-empty value; document the precedence rule
  in a docstring.
- `compare_timestamps(file_info: FileInfo, timestamps: dict) -> dict` —
  returns, per field, `{value, matches_file_modified: bool}`. Missing values
  are `None`, never invented.
- No UI imports here; pure logic only.

### Acceptance criteria

- [ ] `execute_command` returns structured results for a valid file, a
      missing file, and a bad argument — no exceptions escape.
- [ ] `get_timestamp_fields` returns consistent keys for an MP4, a JPEG,
      and a file with no dates (empty dict values, no crash).
- [ ] A quick script (throwaway, not committed) prints timestamps for one
      sample video and one sample image correctly.

---

## Phase 4 — Metadata Viewer page (M4 UI)

**Objective:** When a file is selected in the Explorer, display filesystem
timestamps beside embedded metadata timestamps, highlight mismatches, and
do it all off the UI thread.

### New file: `ui/metadata_panel.py` — `class MetadataPanel(ctk.CTkFrame)`

- `__init__(self, parent)` — builds:
  - Header row: selected file name + "Selected file" badge (mockup style).
  - **Filesystem** group: File name, File size, File Modified.
  - **Embedded** group: MediaCreateDate, DateTimeOriginal, CreateDate,
      ModifyDate.
  - Mismatch highlight: rows whose embedded value differs from
      FileModifyDate get a yellow tint (this is the original problem the
      project exists to solve — make it visible).
- `show_file(file_info: FileInfo)` — fills filesystem columns instantly
  from `FileInfo`; resets embedded columns to "…".
- `load_metadata(file_info: FileInfo)` — starts a worker thread running
  `metadata.read_metadata` + `get_timestamp_fields`, posts the result to a
  queue; a `_poll_metadata_queue()` on the UI thread fills the embedded
  columns. Reuse the existing queue pattern from the update check.
- `clear()` — reset all fields (used when selection is cleared).

### `ui/main_window.py` changes

- `on_file_selected(file_info)` — calls `metadata_panel.show_file(...)` and
  switches to (or stays on) the Viewer page with the panel loaded.
- Wire `self.selected_file` into the status bar.

### Acceptance criteria

- [ ] Selecting a file in the Explorer shows filesystem values immediately;
      embedded values appear after the worker finishes.
- [ ] A file whose `DateTimeOriginal` ≠ `FileModifyDate` shows the mismatch
      highlight.
- [ ] Rapidly clicking different files does not interleave stale results
      (guard: ignore results for a file that is no longer selected, or
      cancel-by-check).
- [ ] A file with no embedded dates shows "—" placeholders, no crash.
- [ ] UI never freezes while a metadata read is in flight.

---

## Later phases (outline only — specced when reached)

- **Phase 5 (M5):** Metadata editor — source/destination tag selection,
  change preview, dry run.
- **Phase 6 (M6):** Batch processing engine — worker pool, progress
  reporting, pause/resume/cancel, monitor page.
- **Phase 7 (M7):** Verification and history — re-read after write,
  before/after comparison, logs, history page, report export.
- **Phase 8 (M8):** Polish — persistent settings, themes, packaging.

## Review workflow

1. Preetthee implements the current phase and runs it.
2. Preetthee says "review phase N"; assistant reads the files and reports bugs,
   design issues, and acceptance-criteria gaps.
3. Fixes are iterated until all checkboxes pass, then the next phase is
   assigned with detailed guidance.