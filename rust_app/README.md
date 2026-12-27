# MD Studio (Rust)

A native Windows desktop port of the MD Studio media-metadata manager, built on
[gpui](https://github.com/zed-industries/zed) (the UI framework behind Zed).
It mirrors the Python desktop app feature-for-feature: same scan engine
semantics, same mismatch rules, same backup/restore flow, same settings.

The Python `core/` package at the repository root remains the single source of
truth for the metadata rules; this port re-implements them in Rust and is
validated against the Python oracle (`core/processor.py`, `core/metadata.py`).

## Build

Requires Rust (stable, GNU toolchain on Windows) and ExifTool on `PATH`
(optional — the built-in Rust engine is used when ExifTool is absent).

```powershell
cargo build --release
.\target\release\md_studio_rs.exe
```

Headless helpers used for testing:

```powershell
# Scan a folder and print mismatch counts
.\target\release\md_studio_rs.exe --scan-cli <dir> <recursive:0|1>
# Find and restore .bak siblings of media files in <dir>
.\target\release\md_studio_rs.exe --restore-cli <dir>
```

Set `MDS_AUTO_SCAN=<dir>` to start a scan of `<dir>` on launch.

## Feature parity with the Python desktop app

- Folder scan (non-recursive by default) with per-file metadata read.
- Mismatch detection: filesystem date vs embedded EXIF/XMP dates, with the
  same parse-strictness rules as the Python oracle (ExifTool dates may carry
  timezone offsets; only wall-clock values are compared).
- Explorer list and grid views, with a persisted toggle. Grid tiles match
  the Python layout and show thumbnails (JPG/PNG/BMP/TIFF/WebP/GIF, decoded
  off the UI thread and cached by path+mtime); HEIC and videos keep their
  kind icons, same policy as the Python app.
- Batch fix with a source picker: two filesystem sources (file modified,
  file created) and four embedded-field sources (EXIF DateTimeOriginal,
  CreateDate, ModifyDate, XMP Date) — copy from any of them onto the rest.
- `.bak` backups before every write (`name.ext.bak`), restore-backups flow
  with confirmation and a one-time "delete the backups?" question
  (kept by default), compatible with backups written by the Python app.
- Metadata editor panel, history page, settings (engine choice, backups,
  scanning defaults) and dark/light themes.

## Known gaps

- Sentry crash reporting is wired into the Python desktop and Android apps
  only; the Rust port does not report errors yet.

Built for Preetthee.