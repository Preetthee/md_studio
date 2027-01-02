# MD Studio — Session Handoff (2026-12-23)

> **STATUS UPDATE (2027-01-02, bug-hunt pass, Preetthee request):** tested
> the desktop app and both engines against real media and researched
> real-world ExifTool/Google Photos date bugs (GitHub issues empty, Sentry
> `md-studio-android` zero issues in last 90 days, so bugs came from online
> ExifTool/gallery date research plus local reproduction). Fixed:
> - **Video UTC double-shift (MP4/MOV/M4V):** ExifTool stores QuickTime
>   dates as UTC; both engines copied local wall clocks into UTC fields
>   without conversion, so Google Photos (UTC-aware) showed videos shifted
>   by the timezone. ExifTool engine now passes `-api QuickTimeUTC=1`
>   on every call; the Python engine converts naive local datetimes to UTC
>   seconds since 1904 on write and formats reads back in local time.
>   Verified on a real MP4 (write + already-correct): UTC boxes correct,
>   ExifTool `-validate` OK, all four app comparisons true.
> - **Stale `OffsetTime*` tags after date fixing:** a HEIC with camera
>   offset `-05:00` kept it after dates were rewritten, producing
>   composite `12:00:00-05:00` instead of local `+06:00` (apps honouring
>   offsets show shifted hours). Both engines now sync already-present
>   `OffsetTime`/`OffsetTimeOriginal`/`OffsetTimeDigitized` tags to the
>   new date's offset for JPEG/HEIC/PNG (PNG only `OffsetTimeOriginal`);
>   missing offset tags are not created (avoids EXIF 2.31 validator
>   warnings on older ExifVersion data). Verified on the real HEIC and
>   22 real JPEG/HEIC samples, both engines: validate OK, all composites
>   now `+06:00`.
> - **EXIF TIFF rebuild bugs (`tiff_core.py`):** wrong type sizes
>   (RATIONAL/DOUBLE/ASCII inline), sub-IFDs not followed (Interop),
>   IFD1/thumbnail lost on rebuild, missing ExifIFD not created, pointers
>   not relocated; JPEG/HEIC/PNG writers now guard segment-size overflow
>   and malformed containers (`OSError/struct.error/ValueError/IndexError`),
>   and `python_engine` catches per-file write exceptions. Fixed real-sample
>   `heic_samplefilehub.heif` verification failure and overlapping-IFD
>   warnings; all 22 real samples pass both engines with thumbnails,
>   camera fields and image decoding intact.
> - **HEIC edge cases (`heic_exif.py`):** creating an Exif item in a HEIC
>   without one appended raw payload bytes after the last box (ExifTool
>   warning "Unknown trailer with invalid atom size"); it now appends a
>   proper `mdat` box and closes an open-ended trailing box first. A
>   zero-length/unparseable single-extent Exif item (e.g. ExifTool `-all=`
>   placeholder) is repointed at a fresh payload in a new mdat instead of
>   failing. Payload growth now bumps every top-level mdat (multi-mdat
>   files) and no longer double-shifts method-1 idat-relative extents.
>   Verified with synthetic missing/empty/open-tail/multi-mdat HEICs and
>   the real stripped HEIC; ExifTool `-validate` OK.
> - **PNG duplicate/format/parity fixes (`png_exif.py`):** duplicate
>   tIME/tEXt/eXIf chunks were only half-updated so a stale last chunk
>   won on read; all matching chunks are now rewritten (ExifTool parity).
>   `create-date` tEXt now writes RFC 3339 `+06:00` (was `+0600`). Existing
>   eXIf `ModifyDate`/`CreateDate` copies are updated alongside tIME/tEXt
>   so EXIF-only readers never see stale dates (ExifTool parity).
> - **Tests:** `md_new_smoke.py` and `md_v3_extra.py` both `FAILURES: []`;
>   32 malformed/truncated/zero-byte media fuzz files caused zero raised
>   exceptions across read/write on both engines; pyflakes and
>   `compileall core ui utils` clean. No Android/Rust files touched;
>   no new tag/release cut.

> **STATUS UPDATE (2027-01-02): v2.0.0 RELEASED** (Python desktop v2
> + native Android v2). Preetthee gave the go-ahead after the desktop UX
> pass; tag `v2.0.0` is at `a504a70`, release:
> https://github.com/Preetthee/md_studio/releases/tag/v2.0.0
> - **CI release changes (`98bc320`, `a504a70`):** `.github/workflows/android.yml`
>   now builds the native Android v2 Gradle release APK (`android/`,
>   `:app:assembleRelease`, JDK 21, runner Android SDK) instead of the legacy
>   Kivy build, verifies its signature/version, and uploads
>   `MD-Studio-<tag>-android.apk`; it has a `dry_run` input for build checks.
>   The `android-actions/setup-android@v3` action failed (`sdkmanager tools`
>   package no longer exists), so the workflow uses the runner's
>   `/usr/local/lib/android/sdk` directly and accepts licenses. The release
>   workflow notes were rewritten for v2.0.0 (desktop Python 2.0.0 + native
>   Android 2.0.0; Rust exe not included this release, `rust_app` unchanged
>   at 1.6.1). Release body was reformatted cleanly via the API after the
>   workflow created it (the Windows PowerShell here-string doubled blank
>   lines).
> - **CI verification:** Android dry run `53203873865` success before
>   tagging (release APK signed with stable cert `4e34b531…f96007`,
>   versionName `2.0.0`, versionCode `200000001`, package
>   `org.preetthee.mdstudio`). Release workflow run `53204407573` success;
>   Android release workflow run `53204556722` success.
> - **Release assets (all uploaded, sha256 matches GitHub digest):**
>   - `MD-Studio-Setup-2.0.0.exe` — 18,249,502 bytes, sha256
>     `750f8b05fc28c1d8aa0205083bfe0c1c78806d01e4f1c400cd63ce78becfbc46`;
>     ProductVersion `2.0.0`.
>   - `MD-Studio-v2.0.0-windows-portable.zip` — 23,477,700 bytes, sha256
>     `783b9522cc617bcc371ccd3fbf3ccd871380ce71ef7ad01ac2074163c584e676`;
>     `MD Studio/version.txt` = `2.0.0`; extracted build launched to the
>     MD Studio window and exited cleanly (code 0).
>   - `MD-Studio-v2.0.0-macos-arm64.zip` — 19,826,777 bytes, sha256
>     `ff8da9e81934dedc336bc80936962b27529a10051aecc1981467fb958d384c10`;
>     `version.txt` = `2.0.0`.
>   - `MD-Studio-v2.0.0-macos-intel.zip` — 21,232,917 bytes, sha256
>     `aa4746cff8783cbb6d45f5c4c19ab98f375155002b9c7df1b9caf4dda80aa5fe`;
>     `version.txt` = `2.0.0`.
>   - `MD-Studio-v2.0.0-android.apk` — 18,143,175 bytes, sha256
>     `0e6e621b33fc10e9466423d7e26f66f4be50197b17a0a3da95b273d057bcbdba`;
>     native Android v2 release APK, zips intact, signed with stable key.
> - **Still pending/user-side:** real-device Android checks (SAF picker,
>   thumbnails, batch/restore, theme/settings, upgrade over v1.6.1), README
>   screenshots still show the pre-v2 UI.

> **STATUS UPDATE (2027-01-01, Python desktop UX pass):** mobile-style
> multi-select, smooth resizing, animations, async restore; exe rebuilt
> (2.0.0, local only — NOT released).** Preetthee asked for multi-file
> selection, smoother window resizing, and smooth UI transitions in the
> Python desktop app (`main.py` + `ui/`, CustomTkinter). `android/`,
> `rust_app/`, `androidui/` and `buildozer.spec` were left untouched.
> - **Multi-select (Android v2 parity):** every row/tile has a checkbox;
>   toolbar adds `Select all`, `Select mismatches`, `Clear` and an
>   `N of M selected` label. Freshly scanned files start selected so the
>   existing batch-all workflow is unchanged. Selection is keyed by path so
>   it survives list/grid switches and column reflow; a plain click still
>   opens Metadata Preview. Status bar shows `N files · M selected`;
>   Monitor's Job setup header shows `Scope: M of N selected`. Batches and
>   Restore Backups act only on checked files (Restore falls back to the
>   whole loaded folder only when nothing is checked); starting a batch
>   with loaded files but an empty selection logs a yellow hint instead.
> - **Date-status chips:** a background worker batch-reads metadata
>   (`read_metadata_json_many`, chunks of 25) and flags each file as
>   `mismatch`, `match` or `no date` via `get_timestamp_fields` /
>   `compare_timestamps`; chips render in list rows and grid tiles.
>   `Select mismatches` waits and re-applies if the check is still running;
>   finished batches trigger a fresh check; selection survives the refresh.
>   `core/metadata.py::_matches` now compares whole-second wall clocks
>   (Android v2 `withNano(0)` parity) and accepts ExifTool's rounded-up
>   second, so freshly fixed files report `match` instead of a permanent
>   fraction mismatch.
> - **Resize performance:** `<Configure>` events are coalesced with a
>   trailing debounce (220 ms in Explorer, 140 ms window-level); the canvas
>   window is resized only when its width/height actually changed and the
>   scrollbar is left alone while a resize is pending. Grid reflow reuses
>   and repositions existing tiles (bounded pool: 2 spans around the
>   viewport) instead of destroying/rebuilding them; the list keeps an
>   overscan band of rows. Explorer responsive layout hides the 344 px
>   Metadata Preview column when the split is narrower than 880 px and
>   re-packs it before the browser when widened. List header now includes a
>   DATE column aligned with the row labels.
> - **Animations:** lightweight self-cancelling Tk `after` helpers in
>   `ui/theme.py` (ease-out cubic, `MD_STUDIO_DISABLE_ANIMATIONS=1` kill
>   switch for tests/reduced motion). Used for page slide-in on navigation
>   (`place` with `pack` fallback), sidebar active-pill cross-fade, status
>   bar text/dot color tween, and Monitor progress-bar easing. Rapid
>   navigation cancels stale transitions and always settles on the last
>   page/pill.
> - **Async restore:** Restore Backups now runs backup search, restore
>   copies and optional `.bak` deletion on daemon workers with a 60 ms poll
>   and a generation guard; only confirmation dialogs and log lines run on
>   the UI thread. Re-entry while busy is refused; destroy/theme rebuild
>   cancels polls and animations. Selected-only restore filters found
>   backups to the selected originals and reports the scope in the confirm
>   dialog.
> - **Verification:** `compileall` clean; `pyflakes` clean on all changed
>   files (remaining pyflakes notes are pre-existing unused imports in
>   untouched `core/processor.py`, `core/verifier.py`, `core/engines/`).
>   Source GUI smoke 45/45 PASS (selection, mismatch chips, queued
>   mismatch select, grid reflow reuse, responsive layout, animations);
>   extra integration 34/34 PASS including a real ExifTool batch on temp
>   JPGs (selected b/d rewritten, unselected a/c untouched, backups only
>   for selected, mismatch refresh flips only selected to `match`), async
>   restore (worker thread confirmed, selected scope, delete only selected
>   `.bak`, unselected `.bak` preserved, no-backup message), disabled
>   animation snaps, light/dark rebuild; page-build fallback +
>   main/thread exception hook regression PASS. 240-file resize bench:
>   list `_apply_resize` 1.9 ms total over 18 resize steps; grid first
>   cycle 208 ms total (tile creation), second cycle 2.9 ms, tile pool
>   bounded at 42 tiles. Screenshots reviewed at 1280 and 960 widths.
> - **Exe build (local, gitignored, not released):** `scripts\build_exe.ps1
>   -Version 2.0.0` → `dist/MD Studio/MD Studio.exe` (7,171,472 bytes,
>   sha256 `4f2a2726…4c7039`), `version.txt` = `2.0.0`. Frozen exe launched
>   (ExifTool v13.64 connected) and exited cleanly with code 0.
> - **Not done yet:** publishing the desktop 2.0.0 exe (waits for
>   Preetthee's explicit go-ahead), refreshing README screenshots, and
>   real-device Android testing.

> **STATUS UPDATE (2026-12-31): Python desktop UI rebuilt
> ("Charcoal & Amber" Material 3 Expressive), crash-proofed, and Windows
> exe rebuilt (2.0.0, local only — NOT released).** Preetthee asked for
> the Python desktop app (`main.py` + `ui/`, CustomTkinter) to match the
> Kotlin/Jetpack Compose Android v2 look and be crash-proofed the same
> way. `rust_app/`, `androidui/`, `buildozer.spec` and `android/` were
> left untouched.
> - **UI/design system:** `config.py` dark/light palettes gain Material 3
>   tokens (surface roles, primary/secondary/tertiary/error, outline,
>   warning colors) alongside all historical keys. New `ui/theme.py`
>   centralizes typography, radii (8/12/18/22/28), cards, tonal buttons,
>   chips, status dots, icon discs, option menus, switches, checkboxes,
>   dividers and datetime formatting. Sidebar, window shell/status bar,
>   Dashboard, File Explorer (list/grid + empty state), Metadata Preview,
>   Metadata Editor/Monitor, History and scrollable Settings were all
>   restyled. Fixed settings switches rendering in the wrong parent,
>   light-mode root/card background seams, and the Explorer empty state
>   being clipped on the initial page.
> - **Crash-proofing:** `main.py` initializes logging/Sentry first, then
>   installs main- and worker-thread exception hooks
>   (`telemetry.install_exception_hooks`). Startup/main-loop failures log,
>   capture to Sentry, flush, show a native `MessageBoxW` (Tk fallback),
>   and exit 1; telemetry is always flushed on exit. Scan/thumbnail/
>   metadata workers, queue polls, event handlers and callbacks are
>   guarded across every panel; processor crashes end the batch cleanly as
>   a failed job; malformed `history.json`/`settings.json` entries are
>   tolerated; each page in `MainWindow.build_pages` falls back to an
>   in-place "Section unavailable" card with Reload instead of taking the
>   app down. Media I/O stays off the Tk main thread.
> - **Sentry verified:** source events deliver as
>   `md-studio-desktop@dev` (`component=desktop`, environment
>   development); a deliberate startup-failure probe against a copy of the
>   frozen exe delivered `md-studio-desktop@2.0.0` (`component=desktop`,
>   environment production, platform win32). Both land in the shared
>   project `md-studio-bi/md-studio-android` (the baked DSN's project;
>   desktop vs Android is separated by release prefix and `component`
>   tag). Synthetic verification issues were resolved.
> - **Verification:** `compileall` + `pyflakes` clean; source GUI smoke
>   across all pages, grid/list toggle, malformed history/settings,
>   light/dark rebuild, page-build fallback and error paths; real ExifTool
>   batch on temp JPG copies (2 files completed, metadata verified,
>   `.bak` backups created, History entry recorded) plus a synthetic
>   processor crash; thread/main/startup exception hook tests. Android v2
>   work untouched (`ef69f38`).
> - **Exe build (local, gitignored, not released):**
>   `powershell -ExecutionPolicy Bypass -File scripts\build_exe.ps1
>   -Version 2.0.0` → `dist/MD Studio/MD Studio.exe` (7,145,945 bytes,
>   sha256 `7934d0c1…e0dd9d`) with `version.txt` = `2.0.0`, bundled
>   `_internal/assets` and `_internal/tools/exiftool.exe`. Frozen exe
>   launched and screenshotted (ExifTool v13.64 connected), clean exit 0;
>   fatal-startup probe showed the native dialog, exited 1, and reported
>   to Sentry.
> - **Not done yet:** publishing the desktop 2.0.0 exe (waits for
>   Preetthee's explicit go-ahead), refreshing README screenshots to the
>   new UI, and real-device Android testing noted below.

> **STATUS UPDATE (2026-12-30): Android v2 native rewrite
> (Kotlin + Jetpack Compose) built, NOT released.** Preetthee asked for the
> Android app to be rewritten in Kotlin + Jetpack Compose (Material 3
> Expressive) as v2.0.0 with feature parity to Kivy v1.6.1. The Kivy app
> (`androidui/`, `buildozer.spec`) stays in place and the Python/Rust
> desktop builds are untouched.
> - **New project `android/`** (self-contained Gradle build, not wired into
>   CI yet): Gradle 9.7.1, AGP 9.5.3 (built-in Kotlin), Compose compiler
>   plugin 2.5.0, compileSdk 37.1, targetSdk 36, minSdk 24, Compose BOM
>   2026.12.00 (Material3 1.5.0), lifecycle 2.11.1, activity-compose
>   1.13.1, coil3 3.7.0 + coil-video, exifinterface 1.4.2, sentry-android
>   8.54.0.
> - **Package/version:** `org.preetthee.mdstudio`, versionCode
>   `200000001` (> v1.6.1's `102410601`; last digit bumped for the
>   desugaring crash fix), versionName `2.0.0`; signed with
>   the committed `mdstudio-debug.keystore` for both debug and release
>   (cert SHA-256 `4e34b531…f96007`), so it installs in place over
>   v1.6.1. Verified both APKs with `aapt2 dump badging` and
>   `apksigner verify --print-certs`.
> - **Crash fix (2026-12-30, Preetthee reported v2 crashing):** the first
>   v2 build used `java.time` (`HistoryStore` formatter, `Metadata`,
>   `Models`) with minSdk 24 but no desugaring, so it threw
>   `NoClassDefFoundError` at startup on Android 7/8 (API 24/25). Enabled
>   core library desugaring (`isCoreLibraryDesugaringEnabled = true`,
>   `com.android.tools:desugar_jdk_libs:2.1.5`); lint `NewApi` errors
>   dropped 67 → 0 (overall lint 0 errors / 25 warnings). Sentry hardened
>   for debugging: manual init only (`io.sentry.auto-init=false`), wrapped
>   in try/catch so telemetry cannot block startup, `isDebug` in debug
>   builds, thread + stacktrace attachment, `ACCESS_NETWORK_STATE` added so
>   envelopes cache/retry offline, and ViewModel I/O blocks now capture
>   exceptions to Sentry and fall back safely instead of crashing.
> - **Verification (Android emulators, 2026-12-30):** installed both
>   APKs on API 24 (Android 7.0) and API 36 (Android 16). Cold start
>   reaches the Access screen; on API 24 the release build also scanned
>   `/sdcard/DCIM/Camera` in direct mode, detected a wrong EXIF date,
>   wrote the fix and created the `.bak` backup, and the final debug APK
>   upgraded in place over the earlier release build. Sentry delivery
>   verified: "Envelope sent successfully", release
>   `md-studio-android@2.0.0` appears in `md-studio-bi/md-studio-android`
>   with sessions and crash-free 100% (no open issues).
> - **Architecture:** single `MainActivity` + `MdStudioViewModel`
>   (StateFlow/UDF), `MdStudioApp` root with screens Access / Picker /
>   Files / Settings / History, `FileDetailSheet`, AlertDialogs for
>   restore/delete/clear-history, Snackbar toasts. Theme "Charcoal &
>   Amber" via `MaterialExpressiveTheme` + `LocalMdColors`. Sentry DSN
>   baked in `BuildConfig.SENTRY_DSN`, release
>   `md-studio-android@2.0.0`, traces 0.1 prod / 1.0 debug.
> - **Storage:** SAF folder picker (`OpenDocumentTree` + persisted URI) as
>   the primary path; optional All-files access (`MANAGE_EXTERNAL_STORAGE`
>   / legacy runtime permissions) for direct paths. `FileStore` provides
>   in-place random access (`PfdRandomAccess` via pread/pwrite/ftruncate;
>   `FileRandomAccess` for direct paths), sibling `.bak` creation/restore
>   /delete, and media rescan in direct mode only.
> - **Engine port:** `engine/` reimplements the Python built-in engine in
>   Kotlin — TIFF/EXIF (`TiffCore`), JPEG (`JpegExif`), PNG (`PngExif`,
>   eXIf/tEXt/iTXt/zTXt with zlib), HEIC (`HeicContainer`/`HeicExif`),
>   MP4/MOV (`VideoEngine`). Fixed a real bug ported into
>   `TiffCore.serializeTiff` (sub-IFD pointer count written as u16 instead
>   of u32).
> - **Parity evidence:** 42 JVM unit tests pass
>   (`:app:testDebugUnitTest` with `MD_DIFF_CASES` set): CoreTest 11,
>   ProcessorTest 12, DataModelsTest 6, EngineTest 12,
>   DifferentialParityTest 1. The differential test
>   (`DifferentialParityTest.kt`, enabled by env
>   `MD_DIFF_CASES=<cases.json>`; skipped when unset) replays 46
>   Python-recorded fixtures (JPEG/PNG/HEIC/MP4 read maps, error lists and
>   byte-exact post-op outputs) through the Kotlin engine — all 46 match
>   byte-for-byte. UI strings/flow mirrored from `androidui/app.py` and
>   `androidui/flow.py`.
> - **Build outputs (local, not release assets):**
>   `android/app/build/outputs/apk/debug/app-debug.apk` (25,892,352 bytes,
>   sha256 `f1853a97…d1686564`) and
>   `android/app/build/outputs/apk/release/app-release.apk` (18,143,175
>   bytes, sha256 `d91d3fb8…a095ed1`). Build with JDK 21 and
>   `.\gradlew.bat :app:assembleDebug` / `:app:assembleRelease` from
>   `android/` (see `android/local.properties` for the local SDK path —
>   ignored by git).
> - **Pending:** Preetthee's real-device check of the fixed APK (N1):
>   SAF folder picker/provider behavior, thumbnails, batch cancel/restore,
>   settings/theme, in-place upgrade over v1.6.1 on the phone. Emulator
>   smoke checks passed (API 24 + API 36 launch, direct-mode scan/fix/
>   backup, Sentry delivery). GitHub Actions for the Gradle build is
>   **not** added yet; release/deploy waits for Preetthee's explicit
>   go-ahead after on-device checks.

> **STATUS UPDATE (2026-12-30, earlier): v1.6.1 RELEASED** (Python desktop
> scroll fix + Android glyph/ANR fixes).
> - Tag `v1.6.1` at `81fec32`; release
>   https://github.com/Preetthee/md_studio/releases/tag/v1.6.1.
>   Contains `340861f` (desktop scroll/DPI fix), `4a2ebb7` + `bad0949`
>   (Android glyph/ANR fix), and `81fec32` (Rust crate bump 1.6.0 → 1.6.1
>   + release notes).
> - Release notes updated: new **Desktop (Python)** section documents the
>   scroll-wheel/DPI blank-space and full-width row fix; **Android**
>   section now describes ASCII kind badges (no full-resolution
>   thumbnails), plain-word controls, History, Sentry, and stable signing
>   instead of the removed thumbnails.
> - Rust 1.6.1 rebuilt locally (`cargo build --release`; `--scan-cli`
>   smoke passed) and attached as `md_studio_rs-1.6.1-windows-x64.exe`
>   (40,312,993 bytes, sha256
>   `03199a50fb8e80837729f8f61d99e659558c7b293538275598ca499a42cbdf78`).
> - Release CI run `52689331006` success (windows-build + macOS arm64 +
>   macOS intel); Android CI run `52689501040` success. All six assets
>   attached and verified:
>   - `MD-Studio-Setup-1.6.1.exe` (18,195,828 bytes, sha256
>     `78afad6d5b6566509b4f587b3b9e3c4d583b23417b9c76aab93faf5eabda077d`;
>     ProductVersion `1.6.1`).
>   - `MD-Studio-v1.6.1-windows-portable.zip` (23,420,713 bytes, sha256
>     `9a3d603024ce3864ab241997ee75ba3f82b60d6b9f6a8f1c18ea89703542ab1e`;
>     `MD Studio/version.txt` = `1.6.1`).
>   - `MD-Studio-v1.6.1-macos-arm64.zip` (19,770,302 bytes, sha256
>     `516c28fcbd124f93eb4f7febb5d94fbb518a3da1413fe40a4fb06ab70ae33c3b`)
>     and `MD-Studio-v1.6.1-macos-intel.zip` (21,176,343 bytes, sha256
>     `7c9d6c606ac6f1c8865bf68e0941855986992263e0512c8d91b5fa9f90259f72`);
>     both contain `MD Studio/version.txt` = `1.6.1`.
>   - `mdstudio-1.6.1-arm64-v8a-debug.apk` (32,574,717 bytes, sha256
>     `ac2e875725ad40fb5618709537e0b0e1be0cf392e9ed103c7afba1dea93fd643`);
>     manifest versionName `1.6.1` + `INTERNET`; no `AsyncImage`/
>     `thumb_path`/`MEDIA_ICONS`, zero missing-glyph strings, History +
>     ScrollView + Sentry present; v2/v3 signers match the committed
>     keystore (cert SHA-256 `4e34b531…f96007`, installs in place over
>     v1.6.0/v1.5.0).
> - N1/N2/N3 on-device acceptance checks remain user-side.

> **STATUS UPDATE (2026-12-30, earlier): Python desktop scroll-wheel
> blank-space fix.** (User report: "The scroll wheel creates additional
> space in the python build one.")
> - **Root cause:** `ui/file_browser.py`'s virtualized list/grid mixed raw
>   Tk canvas coordinates (`scrollregion`, `canvasy()` and the render-slice
>   maths using `ROW_HEIGHT`/tile constants) with CustomTkinter's DPI
>   scaling. On 125%/150%+ Windows displays CTk scales row/tile sizes and
>   `.place()` x/y offsets, so rows landed at 1.x their logical offset while
>   the scrollregion stayed unscaled — wheel scrolling left large blank
>   space and clipped items. At 100% the CTk frames also shrank to their
>   labels' requested size (323×28 instead of full width×34), misaligning
>   rows from the column headers.
> - **Fix (`ui/file_browser.py`):** list/grid geometry, scrollregion,
>   virtualized slice bounds, grid column count and wheel step all use the
>   widget scaling factor now; rows/tiles call `pack_propagate(False)` and
>   rows use `relwidth=1.0` so they keep full width/height; canvas
>   `yscrollincrement=1` with a pixel wheel step (one list row / grid tile
>   row per notch, delta/120 notches) so Tk clamps exactly at the last item.
> - **Verification:** py_compile + pyflakes clean; Tk harness
>   (`%TEMP%\opencode\fb_scroll_check.py`) PASS at widget scales
>   1.0 / 1.25 / 1.5 / 1.75 / 2.0 for list and grid: row/tile sizes,
>   full-width rows, wheel to bottom with last item flush (no blank gap),
>   top clamp, resize; 150% screenshots show aligned columns and no blank
>   space.
> - Not rebuilt/released yet: the v1.6.0 desktop assets still contain the
>   old Python UI. Rebuild Windows/macOS assets or cut v1.6.1 only on
>   Preetthee's go-ahead.

> **STATUS UPDATE (2026-12-28, earlier): Android fix — missing-glyph tofu
> icons + "isn't responding" ANR.** (User report + screenshots.)
> - **Sentry check:** no Android error/exception exists. The project only
>   has the earlier resolved desktop test error. App logs show the user was
>   running **md-studio-android@1.5.0** (the Sentry + ScrollView v1.5.0 APK),
>   launched 12:11 and 12:30 local; the 12:30 session's last logs are
>   `Loader: using a thread pool of 2 workers` + `AsyncImage` deprecation
>   warnings at 12:30:57, then nothing. An ANR ("MD Studio isn't
>   responding") is an Android main-thread watchdog, not a Python exception,
>   so Sentry does not capture it as an error event.
> - **ANR root cause/fix:** `FileRowWidget` wrapped every image file in
>   `kivy.uix.image.AsyncImage(source=<original full-res photo>)` (up to
>   120 rows), so opening DCIM/Camera decoded/uploaded full-resolution
>   bitmaps on the phone and froze the UI thread. Removed AsyncImage and
>   the thumbnail path entirely; the media tile now shows a plain ASCII
>   badge (`IMG` / `VID` / `FILE` via `androidui.flow.media_badge`). No
>   image memory or loader work on folder open. (`flow.thumb_path` and
>   `_THUMB_EXTENSIONS` removed.)
> - **Tofu glyphs root cause/fix:** Kivy's bundled `Roboto-Regular.ttf`
>   only covers 896 codepoints — no `← → ⚙ ⚠ ✓` or emoji (`📁 🕘 📄 🖼 🎬`).
>   The UI rendered these as ☒ boxes (back/up arrow, gear, folder/recent
>   icons, checkmarks, warning chip). Replaced every one with plain text:
>   picker/files/settings/history back = "Up"/"Back", gear = "Settings",
>   recent/folder rows = names only, selection = `[x]`/`[ ]`, chip =
>   `mismatch`/`match`/`no date`, kind tile = IMG/VID/FILE, history route
>   arrow = `->`. Verified with the bundled Roboto cmap: zero missing
>   glyphs left in `androidui/app.py` / `androidui/flow.py` (em dash,
>   middle dot, ellipsis, curly quotes, `×` are covered).
> - **Verification:** py_compile + pyflakes clean; updated N3 history
>   smoke (20 checks) passes; new stubbed-Kivy glyph/ANR smoke (9 checks:
>   no AsyncImage import, plain-word picker/files chrome, row badge +
>   `[x]`/`[ ]` toggle, zero missing-glyph chars, media_badge mapping).
> - Rebuilt APK from `main` (`4a2ebb7`, CI run `52241318841`, success) and
>   replaced the v1.6.0 asset (`mdstudio-1.6.0-arm64-v8a-debug.apk`,
>   32,574,717 bytes, sha256
>   `579F8073F17C26D1A6547F4E579C096AE6AFAB6FDB35F4AF069F622A65665C3D`).
>   Verified inside the downloaded APK: no `AsyncImage`/`MEDIA_ICONS`/
>   `thumb_path` in the pyc files, `Settings`/`Up`/`Back`/`[x]`/`[ ]`/
>   `mismatch`/`match`/`no date`/`IMG`/`VID`/`FILE`/` -> ` present, zero
>   missing-glyph strings, HistoryScreen + ScrollView + Sentry/DSN present,
>   versionName `1.6.0`, v2 + v3 signers match `mdstudio-debug.keystore`
>   (same key: installs in place over the user's v1.5.0).

> **STATUS UPDATE (2026-12-27, earlier): N4 — v1.6.0 RELEASED.**
> - Tag `v1.6.0` at `e0bab1f`; release
>   https://github.com/Preetthee/md_studio/releases/tag/v1.6.0.
>   Rust crate bumped 1.5.0 → 1.6.0, rebuilt locally (`--scan-cli` smoke
>   passed) and attached as `md_studio_rs-1.6.0-windows-x64.exe`
>   (40,312,786 bytes).
> - Release body now has the Android section (UI overhaul, Sentry,
>   stable signing key + one-time uninstall note) and a Rust desktop port
>   section.
> - Release CI run `52138720853` green (Windows + macOS arm64 + intel).
>   First run failed macOS only: `scripts/build_mac.sh` stamped the `.app`
>   at the wrong path (PyInstaller emits `dist/MD Studio/` onedir +
>   sibling `dist/MD Studio.app`). Fixed in `e0bab1f` to stamp
>   `dist/MD Studio/version.txt` (and the .app Resources when present),
>   tag force-moved; verified portable + both macOS zips contain
>   `MD Studio/version.txt` = `1.6.0`.
> - Android CI run `52138890562`: attempt 1 failed on a transient Maven
>   Central HTTP 429 during Gradle dependency resolution; attempt 2 (no
>   code changes) succeeded. APK
>   `mdstudio-1.6.0-arm64-v8a-debug.apk` (32,574,717 bytes, sha256
>   `18511E1C4CE02715636D2B7203D24D76BBA6F909734582E5B5937CC23A694B2D`)
>   verified: HistoryScreen + history_job_display + ScrollView in
>   `private.tar` pyc files, `sentry_sdk` in `libpybundle.so`, DSN +
>   `utils/telemetry.pyc` in `private.tar`, `INTERNET` permission,
>   versionName `1.6.0`, v2 + v3 signers match the committed keystore
>   cert (SHA-256 `4e34b531…f96007`).
> - All six assets attached (Windows setup/portable, macOS arm64/intel,
>   Rust exe, APK). N1/N2/N3 on-device acceptance checks remain
>   user-side; install the v1.6.0 APK.

> **STATUS UPDATE (2026-12-27, earlier): N3 — Android history viewer
> implemented.**
> - `HistoryScreen` in `androidui/app.py`, reachable from the folder
>   picker header ("History" button) and Settings → HISTORY → "Open
>   history". Lists stored jobs newest first via
>   `utils.logger.get_processing_history`: title `finished — state`,
>   `source → destinations` (source only for restore jobs), counts +
>   elapsed, up to five file names (`(+N more)`); Refresh and Clear
>   (confirmation popup → `clear_history()`, persists `[]`); empty-state
>   message; reloads in `on_enter` so a batch finished just before shows
>   immediately. `app.history_return` keeps Back / hardware Back
>   returning to the opener (picker or settings) without disturbing
>   Settings' own `return_screen`. `on_android_back` and `goto` updated.
> - `androidui/flow.history_job_display(job)` is the pure formatting
>   helper (tolerates malformed/partial records).
> - Verified: py_compile + pyflakes clean; flow/logger logic checks
>   (batch, restore, malformed; temp-store record → newest-first → clear
>   roundtrip); stubbed-Kivy smoke
>   `%TEMP%\opencode\md_studio_android_history_smoke.py` (20 checks:
>   construction, empty state, batch/restore cards, Clear popup
>   cancel/confirm, persistence, screen registration, picker/settings/
>   history navigation + hardware Back). On-device acceptance pending
>   the next APK build.

> **STATUS UPDATE (2026-12-27, earlier): Sentry crash reporting + Android
> startup crash (missing `ScrollView` import) fixed.**
> - **Sentry project** `md-studio-android` (org `md-studio-bi`, platform
>   python), DSN baked into `config.SENTRY_DSN` as a public client key
>   (`SENTRY_DSN` env overrides; empty disables). New `utils/telemetry.py`:
>   `init_telemetry("desktop"|"android")` at startup (`main.py`,
>   `androidui/app.py`); environment `production` for the APK / frozen
>   desktop builds else `development`; `traces_sample_rate` 0.1 prod / 1.0
>   dev; `LoggingIntegration()` forwards the app logger's INFO+ records as
>   Sentry logs; tags `component`, `platform`; release
>   `md-studio-android@<versionName>` (via jnius) /
>   `md-studio-desktop@<version.txt|dev>` (build scripts stamp version.txt,
>   `release.yml` passes the tag). Kivy hook registers an
>   `ExceptionManager` handler that captures + flushes + returns RAISE
>   (Kivy's crash behaviour unchanged); `run_android` flushes on fatal
>   exceptions; desktop `_on_callback_error` calls
>   `telemetry.capture_exception`.
> - `buildozer.spec`: requirements += `sentry-sdk`, permissions +=
>   `INTERNET`; `requirements.txt` += `sentry-sdk`.
> - Verified end-to-end: real desktop app with a temporary startup trigger
>   sent `RuntimeError: Sentry test error ...` to Sentry (issue
>   `MD-STUDIO-ANDROID-1`, then resolved) with readable stack frames
>   (`main.py:39/45`), a trace (`d9cb024b...`) and the verification log.
> - **Android launch crash root cause:** `androidui/app.py` calls
>   `ScrollView()` in 4 screens but never imported it → `NameError` inside
>   `MDStudioApp.build()` (fatal, right after the splash) — the bug behind
>   the failed N1 launch check. Added
>   `from kivy.uix.scrollview import ScrollView`; pyflakes clean on all
>   touched modules.
> - APK rebuilt from `main` (run 52098741551) and attached to release
>   v1.5.0; verified inside the downloaded APK: `sentry_sdk` 3.1.0 +
>   `urllib3` in `libpybundle.so`, DSN in `config.pyc`, `ScrollView`
>   import in `androidui/app.pyc`, `INTERNET` permission in the manifest,
>   signature SHA-256 `4E:34:B5:...:60:07` (same stable key, installs in
>   place over the previous v1.5.0 APK). Awaiting on-device test; any
>   remaining crash lands in Sentry automatically.

> **STATUS UPDATE (2026-12-27, later): N2 — Rust grid view + thumbnails
> implemented.**
> - `rust_app/` now mirrors the Python C3 grid policy: `explorer_view`
>   setting with validation (`settings.rs`), toolbar toggle ("▦ Grid" /
>   "☰ List"), virtualized tile rows via `uniform_list` (TILE 152×172,
>   gap 10, thumb area 128×84, truncated captions, "size · date" meta,
>   `warn_bg` selection), and thumbnails from the `image` crate on a worker
>   thread cached by (path, mtime) with a 200-entry cap (`ThumbUi` in
>   `state.rs`, drained by `poll_thumbs` in the 100 ms poll loop). HEIC and
>   videos keep the kind-icon fallback — same policy as Python.
> - Column count: viewport width minus an estimated 596 px of explorer
>   chrome, Python's `max(1, (w+GAP)/(W+GAP))` formula.
> - gpui API facts confirmed for future work: `RenderImage::new` takes
>   `impl Into<SmallVec<[Frame;1]>>` (`assets.rs`); `Frame::new(RgbaImage)`
>   from `image` 0.25; `img(Arc<RenderImage>)` renders synchronously;
>   `Pixels.0` is private — use `f32::from(pixels)`; `gap(px(..))` comes
>   from `gpui_macros::style_helpers`.
> - Verified: `cargo build` clean; `MDS_AUTO_SCAN` smoke in grid mode shows
>   thumbnails tiling across the panel; list mode regression clean.
> - Next: user acceptance of N2 checklist (persistence, 300-file smoothness,
>   icon fallbacks, light theme), then N3 (Android history viewer), then
>   N4 (cut v1.6.0).

> **STATUS UPDATE (2026-12-27, later): Android crash fix + stable signing.**
> - **User report 1 — crash after the loading screen:** `FilesScreen.
>   __init__` set the default filter chip's state mid-construction, firing
>   `_apply_filter` before `list_box`/`fix_btn` existed (AttributeError in
>   `build()`). Fixed: filter state is set last, after all widgets. Also
>   `button.bind(mode=...)` never set the attribute (Kivy observers don't
>   fire on plain attributes) — now a direct assignment.
> - **User report 2 — "App not installed as package conflicts with an
>   existing package":** each CI run generated a fresh `~/.android/
>   debug.keystore`, so APK signatures differed between releases. Fix:
>   committed `mdstudio-debug.keystore` (alias/password `mdstudio`, 10000
>   days, PKCS12; `*.keystore binary` added to `.gitattributes`), restored
>   from the workflow branch in android.yml alongside buildozer.spec.
> - **Signing verification follow-up (2026-12-27):** the first feedback APK
>   (run 52075379484) was parsed at the APK Signing Block level and found
>   signed with a freshly generated "CN=Android Debug" certificate, NOT the
>   committed keystore — p4a's Gradle template only wires `P4A_RELEASE_*`
>   signing for release builds; the `P4A_DEBUG_*` env vars are not read by
>   p4a at all (0 hits in its source). Fix: android.yml now strips the
>   existing APK Signing Block (apksigner would append a second signer
>   rather than replace it; block layout verified empirically:
>   `[u64 size = total-8][pairs][u64 size copy][magic 16]` immediately
>   before the central directory — removal is byte surgery plus an EOCD
>   central-directory offset fix, checked with zipfile integrity) and
>   re-signs with apksigner (from the SDK build-tools p4a installs) against
>   mdstudio-debug.keystore; `apksigner verify --print-certs` output goes
>   into the CI log. Validated end-to-end locally against the CI-built
>   feedback APK: strip → sign → verify yields exactly one signer,
>   `CN=MD Studio Debug`, SHA-256 `4e34b531...f96007` (the keystore's
>   fingerprint). buildozer.spec documents the local-build equivalent.
> - **User-side:** uninstall the old MD Studio APK once (signature change);
>   every later APK then upgrades in place.

> **STATUS UPDATE (2026-12-27): Android UI overhaul shipped for feedback.**
> - **`androidui/app.py` rewritten (Material-style layout):** card rows with
>   media tiles (thumbnails for Kivy-decodable images when the folder is
>   ≤120 files, kind icons otherwise), mismatch/match chips, per-file detail
>   popup (filesystem create/modify + every embedded field, green/red by
>   `matches_file_modified`), search field, filter chips (All / Mismatched /
>   Matched / No dates), select-all / select-mismatches / clear shortcuts,
>   styled toggle pills (Subfolders, Source, Backup), progress bar during
>   batches, redesigned permission screen.
> - **Folder picker:** quick-access shortcuts (DCIM, Pictures, Movies, …),
>   persisted recent folders (`recent_folders` added to `utils/settings.py`
>   DEFAULTS), gear → Settings.
> - **Settings screen (new):** dark/light theme switch (mirrors desktop
>   palettes via `config.apply_theme` + full UI rebuild), recursive-scan and
>   backup defaults (now persisted from the Files screen too), engine info +
>   switch when an alternative engine is available, about section.
> - **Restore-backups flow on Android (desktop parity):** Files screen
>   "Restore backups" → `find_backups` over the open folder (+ subfolders
>   when recursive) → confirm modal → `restore_backups` on a worker thread →
>   one "delete .bak?" question (kept by default), same semantics as
>   `ui/monitor_panel.py`. History recorded via `record_result`.
> - **MediaStore rescan** after batch fixes and restores (`android.media.
>   MediaScannerConnection.scanFile` via jnius, best-effort) so Google
>   Photos shows the new dates immediately.
> - **`androidui/flow.py` extended (pure logic, tested locally):**
>   `filter_rows`, `quick_access`, `remember_folder`, `backup_directories`,
>   `format_size`, `thumb_path`, `selected_file_paths`; `FileRow` now carries
>   `fields`/`comparison` for the detail popup.
> - **CI:** `android.yml` gains an optional `ref` input — dispatch with
>   `ref=main` + `tag=v1.5.0` builds newer sources but still attaches to the
>   release (version stays the tag's). Feedback APK dispatched this session.
> - **Verification:** `py_compile` clean; flow helpers exercised under the
>   venv Python (format_size, remember_folder incl. limit, filter_rows all
>   modes, backup_directories). Kivy UI itself only runs in the APK.

> **STATUS UPDATE (2026-12-26): Rust gpui port v1.5.0 RELEASED** (`1c5cb8e`,
> tag `v1.5.0`, GitHub release v1.5.0).
> - **Feature parity with the Python desktop app reached:** restore-backups
>   flow (Monitor "Undo a batch" card -> confirm modal -> copy -> one-time
>   ".bak delete?" question, kept by default); Python-compatible backup naming
>   (writes `name.ext.bak`, detects legacy `name.bak`, so both apps restore
>   each other's backups); batch confirm-modal source picker with all six
>   sources (2 filesystem + 4 embedded); light/dark theme switch in Settings
>   (palettes mirrored from `config.py`, persisted); dashboard quick actions.
> - **Port bugs found and fixed while verifying:** gpui `rgb()` drops the alpha
>   byte (modal overlays rendered opaque) — use `rgba()`; `find_backups`
>   legacy-name probe joined against CWD instead of the scanned directory;
>   gpui-pre-windows compiles shaders with fxc.exe (Windows SDK) only when
>   debug assertions are off in release — `[profile.release]
>   debug-assertions = true` keeps release builds SDK-free via the runtime
>   D3DCompile path.
> - **Verification:** headless `--scan-cli` / `--restore-cli` hooks in
>   `rust_app/src/main.rs`; GUI smoke via PrintWindow screenshots (restore
>   modal, bak-delete question, confirm-modal source pills, light theme,
>   v1.5.0 title bar, release-exe dashboard).
> - **CI fix (`46642ba`):** Release runs #8/#9 (both v1.5.0 tag pushes)
>   failed at "Create GitHub release": the android.yml dispatch needs
>   `actions: write` on GITHUB_TOKEN (403 Resource not accessible), and
>   `gh release create` 422s when a tag is re-pushed onto an existing
>   release. Fixed with `permissions: actions: write` plus an idempotent
>   create/upload (`gh release view` guard, `--clobber`). Tag moved to the
>   fix; Release run #10 green, Android dispatch succeeded.
> - **Release assets (final):** Python setup + portable zip, macOS arm64 +
>   intel zips, Android APK (31,705,594 bytes) and
>   `md_studio_rs-1.5.0-windows-x64.exe` (39,007,757 bytes); release body
>   extended with a Rust-port section.
> - **Known gaps:** grid/thumbnail view (list view only). Android UI overhaul
>   still pending.
> - **Direction recorded:** the Rust port is the desktop app going forward;
>   the Python repo stays the source of truth for `core/` and the Android
>   app until an Android rewrite lands.

> **STATUS UPDATE (same day, later session):** §7 steps 1–5 are DONE.
> - §7.1 accepted: user confirmed "filesystem said Dec 19; app copied faithfully".
> - §7.2 done (`f243ec4`): FileCreateDate source — scanner captures
>   `file_create_date` (st_birthtime else st_ctime), processor special-cases
>   it, desktop dropdown + Android Source toggle + preview "File Created" row.
> - §7.3 done (`5ad72fb`): restore-backup — `find_backups`/`restore_backups`
>   in core/processor, "Restore backups" button on the Metadata Editor page
>   (confirm dialog, counts, then a prompt asking whether to delete .bak files;
>   user-chosen: prompt after restore, keep by default). NOTE: the restore
>   helpers were first inserted mid-class and swallowed `run()` — fixed in the
>   Phase G commit; verify `BatchProcessor.run` exists if touching this file.
> - §7.4 done (`321d622`): `_data_dir` write-probes the exe dir and falls back
>   to %LOCALAPPDATA%\MD Studio (installed Program Files build was silently
>   running on defaults).
> - §7.5 done (`860d8fa`): `core/engines/png_exif.py` (37-check smoke vs
>   ExifTool incl. batch E2E, new temp suite
>   `mds_png_engine_smoke.py`), wired into python_engine; all suites re-run
>   green. Docs updated (`79dcba2`). **v1.4.0 tagged and pushed**; Release +
>   Android workflows running — confirm the APK asset got published (a
>   background watcher was left polling the GitHub API).
> - **CI gap found and fixed (`332d585`):** releases created via
>   `gh`+GITHUB_TOKEN never fire `release: published` workflow triggers, so
>   android.yml had never run — no release ever carried an APK. release.yml
>   now dispatches android.yml via workflow_dispatch with the tag as input;
>   android.yml checks out the tag, versions the APK from it, and uploads
>   the APK to the release itself. Backfill for v1.4.0 dispatched manually
>   (ref=main, inputs.tag=v1.4.0). First backfill run failed on Ubuntu
>   26.04 package renames (`libtinfo5`, `openjdk-17-jdk`); android.yml now
>   falls back to metapackages / JDK 21 (`3e6bfb9`). Second backfill run then
>   failed at `build-tools;38.0.0rc2` — buildozer picks the highest version
>   sdkmanager lists and Google now lists an rc that won't install by name;
>   CI patches buildozer to prefer stable build-tools and pins JAVA_HOME to
>   the installed JDK (`8a3764b`), redispatched. Third run then died at
>   "Aidl not found" because SDK **licences were never accepted** (every
>   package install silently skipped). Fix `0312053`: buildozer.spec gains
>   `android.accept_sdk_license = true`, CI pre-creates buildozer's SDK
>   layout and runs `sdkmanager --licenses` up front, and JAVA_HOME now
>   picks temurin 17/21 explicitly (runner default is Java 25). Fourth run
>   got past SDK setup into the p4a build and failed in the libffi recipe:
>   `configure.ac:215: possibly undefined macro: LT_SYS_SYMBOL_USCORE` —
>   known Ubuntu issue, fixed by `libltdl-dev` (kivy/buildozer#1960); added
>   in `bebc69e`. Fifth run reached p4a's pip stage and failed with
>   "charset_normalizer ... android_24_arm64_v8a.whl is not a supported
>   wheel on this platform" — fixed by p4a#3366 (merged 2026-08-24, after
>   the v2026.05.09 tag); spec now pins `p4a.branch = master` +
>   `p4a.commit = 5865575d81d53617784428ee29f57be2716311ea` (`d637b3b`),
>   and android.yml restores buildozer.spec from the workflow branch since
>   the app checkout is the tag (`981bb7e`). Run 51340500614 then failed
>   at `git reset --hard <commit>` ("Could not parse object") because the
>   merge landed on **develop** (p4a's default branch), not master —
>   spec now pins `p4a.branch = develop` (`8e6f655`).
> - **ANDROID APK SHIPPED.** Run 51341739571 (head `8e6f655`) succeeded
>   end-to-end; **`mdstudio-1.4.0-arm64-v8a-debug.apk` (31,675,962 bytes)**
>   is now a v1.4.0 release asset alongside the 4 desktop files.
>   android.yml's full CI-pin set for future releases: rc build-tools skip,
>   SDK licence pre-accept + `android.accept_sdk_license = true`, temurin
>   17/21 JAVA_HOME, `libltdl-dev`, `p4a.branch = develop` +
>   `p4a.commit = 5865575d81d53617784428ee29f57be2716311ea`, and the
>   workflow restores buildozer.spec from the dispatch branch. Keep these
>   pins in sync when bumping p4a.
> - Remaining: user runs the app to review v1.4.0; installed exe needs the
>   new installer to get the DATA_DIR fix; optional cleanup of the A/B temp
>   dir (`%TEMP%\mds_ab_tmp_j71ff7fd`, ~25 GB); stale `_exiftool_tmp` edge
>   unfixed.

Read this first, then continue the work. Everything below is verified state, not speculation.
Where something says "user-reported", it came from Preetthee's own testing.

## 1. Project snapshot

- **What it is:** MD Studio — Windows/macOS/Android media-metadata manager (Python).
  Fixes media timestamps from filesystem dates. Dual-engine: ExifTool default on
  desktop; pure-Python engine (default on Android, zero new dependencies).
- **Repo:** `C:\Users\Preetthee\Videos\md_studio`, remote
  `https://github.com/Preetthee/md_studio.git`. HEAD `b836060` (pushed, tree clean).
  Tag `v1.3.0` released with 4 assets.
- **No hardcoded version string** in app — version lives in git tags only; CI
  rewrites `buildozer.spec` version from the tag.
- **Naming in docs/comments:** "Preetthee", never "owner".

## 2. Completed phases (all committed & pushed)

Phases 1–8, A, C1–C5, Phase B (pure-Python MP4/MOV), release automation,
installer; macOS port (`9c35bd0`); Phase D1 JPEG (`80f64f9`); flashing-terminal
fix (`5a3e9c9`); Phase D2 HEIC (`09098ea`); "owner"→"Preetthee" (`437424e`);
v1.3.0 released; Phase E perf (`b0cac14`); Phase F Android (`dd6a236` +
`b836060`): platform seam (`config.IS_ANDROID`, `core.engines.DEFAULT_ENGINE`,
`create_engine(None)`), `main.py` dispatch, `androidui/flow.py` + `androidui/app.py`
(Kivy core flow), `buildozer.spec` (p4a v2026.05.09, API 34/min 24, arm64-v8a),
`.github/workflows/android.yml` (debug APK on published releases). All smoke
suites green (desktop B-suite 46 checks; Android flow 23; stubbed-Kivy UI 9).

## 3. ACTIVE WORK — Phase G: PNG engine (not started in code, probe phase DONE)

Goal: pure-Python PNG date support in `core/engines/`, shipping as **v1.4.0**
(the first Android APK rides along with that release — user-confirmed timing,
no separate test release).

### Empirical PNG oracle results (ExifTool 13.64, probes 1–7, all verified)

Write routing matrix (what ExifTool writes per destination combination,
on a plain Pillow-written PNG):

| Written tags            | Result chunks                              |
|-------------------------|--------------------------------------------|
| CreateDate alone        | `tEXt` "create-date\0<ISO-8601 w/ offset>" (37 B) |
| ModifyDate alone        | `tIME` (7 B)                                |
| DateTimeOriginal alone  | `eXIf` only (112 B)                         |
| Any pair incl. DTO      | `eXIf` gets ALL written EXIF-table tags + tEXt/tIME for the others |
| Mod+Create (no DTO)     | tEXt + tIME, **no eXIf**                    |
| All three               | tEXt + tIME + eXIf (176 B)                  |

- Chunk placement: new chunks go **between IHDR and the first IDAT** (insertion
  point = before first `$isDatChunk` IDAT/JDAT/JDAA or end chunk; `PNG.pm`
  `%isDatChunk`/`%noLeapFrog`). Verified with ancillary chunks present
  (pHYs/tEXt/PLTE): ExifTool inserts tEXt+tIME+eXIf right before IDAT, keeps
  existing chunks, IDAT payload byte-identical.
- Existing `eXIf`: patched **in place** (same position, same size 128 B when
  it already carries 2 dates); tEXt/tIME inserted after it.
- Existing `tIME`: updated **in place**, not duplicated (probe3 §3).
- **Read priority when both present:** `tIME` beats `eXIf IFD0:ModifyDate`
  (probe6 F1: `-G1` shows IFD0:ModifyDate=1999, PNG:ModifyDate=2015, flat/G3
  reports 2015). Same for tEXt create-date vs eXIf CreateDate (probe5 E8/E9:
  tEXt/tIME win over eXIf). eXIf-only values read normally (E8b).
- tEXt `create-date` format: ISO-8601 **with** offset when written from
  FileModifyDate (`2026-12-22T23:36:36+06:00`); literal no-offset writes read
  back no-offset (`2020:05:06 07:08:09`); `Z` suffix preserved as-is.
- `MediaCreateDate` on PNG: silently dropped, exit 0 — confirms
  `core/capabilities.py` (Option A: skip it for PNG in the Python engine).
- `eXIf` chunk with improper `Exif\0\0` prefix: ExifTool warns, strips 6 bytes,
  read reports nothing; rewrite exits 1. Our engine can ignore this edge or
  tolerate-strip like ExifTool.
- PNG is big-endian ("MM") per `PNG.pm` `SetByteOrder('MM')`.
- Literal `-CreateDate=2020:05:06 07:08:09` lands in eXIf (not tEXt).

### Implementation plan (next agent's job)

1. New `core/engines/png_exif.py` — follow `jpeg_exif.py` pattern; reuse
   `core/engines/tiff_core.py` (payload-agnostic TIFF machinery) for the eXIf
   chunk payload (strip/restore nothing — the PNG eXIf chunk payload is the raw
   TIFF, no `Exif\0\0` prefix when we write it; tolerate-strip the prefix on
   read if present). Mirror ExifTool's routing matrix above:
   - DateTimeOriginal requested → write eXIf (patch in place if it exists and
     has room; else insert before first IDAT; rebuild-if-needed policy per
     jpeg_exif).
   - ModifyDate requested → write/patch `tIME` (in place if present; insert
     before first IDAT otherwise).
   - CreateDate requested → write/patch `tEXt` keyword `create-date`
     (ISO-8601 with local offset; replace existing chunk in place if present).
   - MediaCreateDate → skip (capabilities already says unwritable).
   - Patch-in-place when target chunks exist with room; never touch IDAT.
2. Wire PNG into `core/engines/python_engine.py` (JPEG/HEIC/MP4 already there;
   see its `execute_command` src handling for FileModifyDate/FileCreateDate).
3. Extend D1/D2-style regression suites for PNG (temp dir, see §6). Re-run all.
4. Commit phase; update MILESTONES.md + README; then cut **v1.4.0** with full
   changelog release notes — `release.yml` builds desktop assets, `android.yml`
   attaches the first debug APK automatically. Confirm APK asset published.

## 4. USER-REPORTED ISSUES (this session — investigated, fixes NOT yet implemented)

User message: *"i also need a restore backup. The image thing not working. Its
showing the modify date instead of the creation date. Maybe the selection was
wrong. Recheck. I was modifying the screenshot folder and they went to 19 dec
which wasnt when the ss was taken."*

### 4a. Restore-backup feature (requested, not built)

App makes one-time `.bak` via `copy2` before first write (default on,
user-disableable). There is **no restore path** in the UI. Build: scan the
loaded folder for `*.bak` siblings of media files, restore `X.bak` → `X`
(copy back, confirm dialog, report counts). Decide placement (Explorer or
Metadata Editor page) and whether restore deletes the `.bak` afterwards —
propose to user if unclear. Note: restore must also handle the case where
`.bak` exists but original is missing.

### 4b. Screenshot-folder investigation (done — findings below)

Screenshots folder: `C:\Users\Preetthee\OneDrive\Pictures\Screenshots`
(OneDrive-redirected; `%USERPROFILE%\Pictures` does NOT exist). 294 PNGs,
20 `.bak` files (created Dec 21 10:32 AM, for `Screenshot (407)`–`(426)`).

Verified facts:
- Every processed screenshot has the ExifTool fingerprint: `tEXt create-date`
  + `tIME` + `eXIf`(176 B) between IHDR and IDAT.
- **Embedded dates match filesystem times exactly** on all 20 processed files
  (checked emb-vs-st_ctime and emb-vs-st_mtime, 0 mismatches >120 s). The
  December screenshots `(504)`–`(527)` also carry matching dates (tEXt/tIME/
  eXIf) but have **no `.bak`** — who wrote them is unexplained (see 4d).
- Newest screenshot `Screenshot 2026-12-22 223921.png` has NO embedded dates
  (unprocessed; only IHDR/sRGB/gAMA/pHYs/IDAT/IEND).
- So: MD Studio faithfully copied what the filesystem said. If dates show
  Dec 19 when the user believes the screenshot was taken another day, the
  filesystem times already said Dec 19 before MD Studio ran (OneDrive sync or
  a copy can rewrite times). **Recheck with the user which specific files they
  mean** before concluding anything else.

### 4c. "Modify date instead of creation date" — the actionable gap

The Metadata Editor source dropdown (`ui/monitor_panel.py` line ~95-98) offers
`values=[FILE_MODIFY_SOURCE, *TIMESTAMP_FIELDS]` — i.e. **"FileModifyDate
(filesystem)" plus embedded tags only. There is NO "FileCreateDate
(filesystem)" option.** The Python engine already supports it
(`python_engine.py` lines 361–369 handle `src == "FileCreateDate"` via
st_birthtime/st_ctime), and ExifTool accepts `-Tag<FileCreateDate` natively.
**Fix: add a FileCreateDate (filesystem) source option** to the dropdown
(and make sure `core/processor.py` `_SOURCE_TAG_NAMES`/`build_plan` treat it
like FILE_MODIFY_SOURCE — currently only FILE_MODIFY_SOURCE is special-cased;
a raw "FileCreateDate" source would fall into the embedded-tag branch and
look it up in `timestamps`, which is wrong for a filesystem source). Consider
making the review/comparison use the chosen source. Also consider adding the
same choice to `androidui/flow.py` (currently hardcodes FILE_MODIFY_SOURCE).

### 4d. Unexplained: who wrote dates into `(504)`–`(527)` without `.bak`

Possibilities: a run with backup toggled off (dev log shows "Backup before
write set to True" toggles on Dec 21–22), a run from the dist exe
(`dist\MD Studio\MD Studio.exe`, built Dec 21 11:58 AM, its log
`dist\MD Studio\logs\metastudio.log` is 0 bytes), or the installed app.
Installed app is `C:\Program Files\MD Studio` (installed Dec 22 10:27 PM,
exe Dec 22 12:19 AM) — **it has NO settings.json and NO logs** in its dir:
frozen-Windows DATA_DIR = exe dir = Program Files, which likely fails to
write without elevation. Check `utils/settings.py` / `utils/logger.py` for
silent failure; the installed app may be running on defaults every launch.
This is worth fixing (fall back to `%LOCALAPPDATA%\MD Studio` when the exe
dir isn't writable) — flag it to the user.

## 5. Environment facts

- Runtime: `.venv\Scripts\python.exe` (Python 3.15.2, customtkinter 6.0.0,
  Pillow 13.0.0). System ExifTool 13.64 on PATH at
  `C:\Users\Preetthee\AppData\Local\Programs\ExifTool\exiftool.EXE`. Full
  ExifTool Perl source available under
  `C:\Users\Preetthee\AppData\Local\Programs\ExifTool\exiftool_files\lib` —
  it is the oracle for tag policy (`Image/ExifTool/PNG.pm`, `WritePNG.pl`).
- Timezone +06:00. ExifTool `-j` returns a JSON **list**; with `-G3` groups
  collapse to `Main:` and some values are strings — probe scripts must index
  `[0]` and check types.
- Kivy has no cp315 wheels — cannot install locally; Android UI validated by
  stubbed-Kivy import smoke + CI APK build only.
- GitHub API: token via `"protocol=https\nhost=github.com\n\n" | git credential fill`;
  no `gh` CLI; PowerShell `Invoke-RestMethod` works.
- Pure-Python engine covers MP4/MOV/M4V/JPEG/HEIC (Pillow 13 cannot read HEIC —
  engine parses it natively). MP4 dates: seconds since 1904, naive local;
  both engines produce byte-identical QuickTime atoms.
- A/B gate on real files PASSED (12.7 GB MP4 + android.heic identical). A/B
  copies ~25 GB in
  `C:\Users\Preetthee\AppData\Local\Temp\mds_ab_tmp_j71ff7fd` (deletable after
  optional Google Photos test; `android_py.heic` there is a reused smoke fixture).
- Known minor edge (unfixed): a killed ExifTool run leaves stale
  `_exiftool_tmp` → next run fails "Temporary file already exists".
- ExifTool recursion-guard quirk affects only tiny synthetic files with bare
  `Exif\0\0` prefix.
- Android APK: arm64-v8a only (armeabi-v7a deferred); debug-signed; sideload,
  not Play Store. Storage via MANAGE_EXTERNAL_STORAGE.
- User-side pending (optional): visual confirm of terminal-flash fix on
  installed exe; M4-mini arm64 zip verification; Google Photos upload of A/B
  copies; **recheck which screenshots the user means** (§4b).

## 6. Where things live

- Smoke/probe suites (temp dir, NOT in repo):
  `C:\Users\Preetthee\AppData\Local\Temp\opencode\` —
  `md_studio_b/c/c3/c5/d1/d2/android/android_ui_smoke.py`,
  `mds_png_probe.py` … `mds_png_probe7.py` (probe2 has the fixed
  `png_chunk` ctype.encode(); probes 3–7 contain the routing-matrix,
  conflict-priority and tIME-update experiments summarized in §3).
- Key repo files: `core/processor.py` (plans/batch, `_READ_CHUNK=25`),
  `core/capabilities.py` (PNG/JPEG/HEIC drop MediaCreateDate — confirmed),
  `core/metadata.py` (PREFERRED_GROUPS=("EXIF","QuickTime","XMP"),
  TIMESTAMP_FIELDS), `core/engines/*` (base/exiftool/python/jpeg_exif/
  heic_exif/tiff_core), `ui/monitor_panel.py` (source dropdown),
  `ui/metadata_panel.py` (preview; shows File Modified + embedded fields),
  `core/scanner.py` (FileInfo, st_mtime only — no st_ctime captured yet;
  adding file_create_date here would be needed for a FileCreateDate source),
  `androidui/flow.py`/`app.py`, `buildozer.spec`, `.github/workflows/
  release.yml` + `android.yml`, `MILESTONES.md`, `README.md`.
- Logs: dev runs → repo `logs/metastudio.log` + `logs/history.json`;
  installed exe → `C:\Program Files\MD Studio` (writes currently failing, §4d);
  dist exe → `dist\MD Studio\logs`.

## 7. Suggested order for the next session

1. Ask the user to clarify §4b (which screenshots showed Dec 19 vs expected)
   — or accept the finding "filesystem times said Dec 19; app copied faithfully"
   and move on.
2. Implement §4c: FileCreateDate (filesystem) source option (scanner must
   capture st_ctime; processor + both engines + UI dropdown + Android flow).
3. Implement §4a: restore-backup feature.
4. Fix §4d DATA_DIR fallback for frozen Windows installs.
5. Finish Phase G (§3): png_exif engine → wire-in → suites → commit →
   cut v1.4.0 (full changelog) → verify Android APK asset published.
6. Commit each phase to git; user reviews by running the app; pushes at the
   assistant's discretion.
