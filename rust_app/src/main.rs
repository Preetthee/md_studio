//! MD Studio (Rust) — desktop app entry point.
//!
//! A from-scratch Rust port of the Windows app: gpui UI (the Arke framework
//! stack) with the same pages (Dashboard, File Explorer, Metadata Editor,
//! Monitor, History, Settings), the Charcoal & Amber palette, and the same
//! core flow (scan → compare → batch-fix with backups and verification).
//! Naming rule: "Preetthee", never "owner". Version comes from the crate
//! manifest only.

#![windows_subsystem = "windows"]

mod config;
mod engine;
mod metadata;
mod processor;
mod scanner;
mod settings;
mod state;
mod ui;

use gpui::{px, size, AppContext as _, Bounds, WindowBounds, WindowOptions};
use gpui_platform::application;

use crate::ui::App;

/// Headless scan test: `md_studio_rs --scan-cli <dir> <recursive>` writes a
/// progress log next to the executable target so scans can be verified
/// without the UI.
fn scan_cli(dir: &str, recursive: bool) {
    use std::io::Write;
    let log_path = std::path::PathBuf::from(
        std::env::var_os("TEMP").unwrap_or_default(),
    )
    .join("mds_scan_cli.log");
    let mut log = std::fs::File::create(&log_path).unwrap();
    let settings = crate::settings::load_settings().0;
    let engine = crate::engine::create_engine(&settings.metadata_engine);
    writeln!(
        log,
        "engine={} available={} version={:?} recursive={recursive}",
        engine.name(),
        engine.is_available(),
        engine.version(),
    )
    .unwrap();
    let (tx, rx) = std::sync::mpsc::channel();
    let start = std::time::Instant::now();
    let dir = std::path::PathBuf::from(dir);
    let handle = std::thread::spawn(move || {
        crate::scanner::scan_pipeline(&dir, recursive, engine.as_ref(), tx);
    });
    let mut files = 0;
    let mut ready = 0;
    let mut finished = false;
    while !finished {
        match rx.recv_timeout(std::time::Duration::from_secs(120)) {
            Ok(crate::scanner::ScanEvent::Files { files: f }) => {
                files = f.len();
                writeln!(log, "[{:?}] Files event: {} files", start.elapsed(), files).unwrap();
            }
            Ok(crate::scanner::ScanEvent::MetaOne { index, .. }) => {
                ready += 1;
                if ready % 50 == 0 || ready == files {
                    writeln!(log, "[{:?}] MetaOne {}/{} (index {index})", start.elapsed(), ready, files)
                        .unwrap();
                }
            }
            Ok(crate::scanner::ScanEvent::Finished) => finished = true,
            Err(err) => {
                writeln!(log, "recv error: {err}").unwrap();
                break;
            }
        }
    }
    handle.join().unwrap();
    writeln!(log, "DONE in {:?}: files={files} ready={ready}", start.elapsed()).unwrap();
    drop(log);
    println!("scan log: {}", log_path.display());
}

/// Headless restore test: `md_studio_rs --restore-cli <dir>` finds .bak
/// siblings of media files in <dir>, restores them over their originals and
/// prints the result. Used to verify the restore-backup flow without the UI.
fn restore_cli(dir: &str) {
    let path = std::path::PathBuf::from(dir);
    let pairs = crate::processor::find_backups(&[path]);
    println!("found {} backup pair(s):", pairs.len());
    for (original, backup) in &pairs {
        println!("  {} <- {}", original.display(), backup.display());
    }
    if !pairs.is_empty() {
        let result = crate::processor::restore_backups(&pairs);
        println!(
            "restored={} recreated={} failed={} errors={:?}",
            result.restored, result.recreated, result.failed, result.errors
        );
    }
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    if args.len() >= 3 && args[1] == "--scan-cli" {
        scan_cli(&args[2], args.get(3).map(|s| s == "1").unwrap_or(false));
        return;
    }
    if args.len() >= 3 && args[1] == "--restore-cli" {
        restore_cli(&args[2]);
        return;
    }
    application().run(|cx: &mut gpui::App| {
        let bounds = Bounds::centered(None, size(px(1200.), px(760.)), cx);
        cx.open_window(
            WindowOptions {
                window_bounds: Some(WindowBounds::Windowed(bounds)),
                titlebar: Some(gpui::TitlebarOptions {
                    title: Some(
                        format!(
                            "{} v{}",
                            config::APP_NAME,
                            env!("CARGO_PKG_VERSION")
                        )
                        .into(),
                    ),
                    ..Default::default()
                }),
                ..Default::default()
            },
            |_, cx| {
                let app = cx.new(|cx| App::new(cx));
                // Test hook: MDS_AUTO_SCAN=<dir> starts a scan on launch.
                if let Ok(dir) = std::env::var("MDS_AUTO_SCAN") {
                    let folder = std::path::PathBuf::from(dir);
                    app.update(cx, |this, _| {
                        this.state.folder = Some(folder);
                        crate::ui::explorer::start_scan(&mut this.state);
                        this.state.nav = "explorer";
                    });
                }
                app
            },
        )
        .unwrap();
        cx.activate(true);
    });
}