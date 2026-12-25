//! Shared application state and the background-thread event plumbing.
//!
//! Scan and batch threads stream events over `mpsc`; a polling task in
//! `main.rs` drains them every 100 ms and mutates the root entity, which
//! repaints the window. Naming rule: "Preetthee", never "owner".

use std::collections::BTreeMap;
use std::path::PathBuf;
use std::sync::atomic::AtomicBool;
use std::sync::mpsc::{self, Receiver};
use std::sync::Arc;
use std::time::Instant;

use crate::engine::Engine;
use crate::metadata::TIMESTAMP_FIELDS;
use crate::processor::{self, BatchEvent, BatchSummary, JobRecord};
use crate::scanner::{self, FileInfo};
use crate::settings::Settings;

#[derive(Clone)]
pub struct ConfirmFix {
    pub source: String,
    pub backup: bool,
    pub files: Vec<FileInfo>,
}

/// Pending restore-backup confirmation: (original, backup) pairs found in the
/// loaded folder(s), plus how many originals are missing (recreated on
/// restore).
#[derive(Clone)]
pub struct RestoreConfirm {
    pub pairs: Vec<(PathBuf, PathBuf)>,
    pub missing: usize,
}

pub struct BatchUi {
    pub rx: Receiver<BatchEvent>,
    pub cancel: Arc<AtomicBool>,
    pub pause: Arc<AtomicBool>,
    pub running: bool,
    pub paused: bool,
    pub total: usize,
    pub index: usize,
    pub current_name: String,
    pub completed: usize,
    pub skipped: usize,
    pub failed: usize,
    pub source: String,
    pub backup: bool,
    pub bak_files: Vec<PathBuf>,
    pub finished: Option<BatchSummary>,
}

pub struct ScanUi {
    pub rx: Receiver<scanner::ScanEvent>,
    pub running: bool,
    pub found: usize,
}

pub struct AppState {
    pub nav: &'static str,
    pub settings: Settings,
    pub engine: Arc<dyn Engine>,
    pub engine_version: Option<String>,
    /// Selection on the Settings page before "Apply engine" is pressed.
    pub engine_choice: String,
    pub folder: Option<PathBuf>,
    pub files: Vec<FileInfo>,
    pub metas: Vec<BTreeMap<String, String>>,
    pub metas_ready: Vec<bool>,
    pub mismatches: Vec<Vec<String>>,
    pub source: String,
    pub selected: Option<usize>,
    pub selected_meta: Option<BTreeMap<String, String>>,
    pub checked: Vec<bool>,
    pub check_all: bool,
    pub batch: Option<BatchUi>,
    pub scan: Option<ScanUi>,
    pub confirm: Option<ConfirmFix>,
    pub restore: Option<RestoreConfirm>,
    pub bak_delete: Option<(String, Vec<PathBuf>)>,
    pub history: Vec<JobRecord>,
    pub toast: Option<(String, bool)>,
    pub toast_until: Instant,
    pub editor_file: Option<PathBuf>,
    pub editor_meta: BTreeMap<String, String>,
    pub editor_edits: BTreeMap<String, String>,
}

impl AppState {
    pub fn new(
        settings: Settings,
        engine: Arc<dyn Engine>,
        engine_version: Option<String>,
    ) -> Self {
        let engine_choice = settings.metadata_engine.clone();
        AppState {
            nav: "dashboard",
            settings,
            engine,
            engine_version,
            engine_choice,
            folder: None,
            files: Vec::new(),
            metas: Vec::new(),
            metas_ready: Vec::new(),
            mismatches: Vec::new(),
            source: processor::FILE_MODIFY_SOURCE.to_string(),
            selected: None,
            selected_meta: None,
            checked: Vec::new(),
            check_all: false,
            batch: None,
            scan: None,
            confirm: None,
            restore: None,
            bak_delete: None,
            history: processor::load_history(),
            toast: None,
            toast_until: Instant::now(),
            editor_file: None,
            editor_meta: BTreeMap::new(),
            editor_edits: BTreeMap::new(),
        }
    }
}

/// Kick off a batch on a background thread; the UI polls events each frame.
pub fn start_batch(
    state: &mut AppState,
    files: Vec<FileInfo>,
    source: String,
    backup: bool,
) {
    let engine = state.engine.clone();
    let cancel = Arc::new(AtomicBool::new(false));
    let pause = Arc::new(AtomicBool::new(false));
    let (tx, rx) = mpsc::channel();
    let cancel_c = cancel.clone();
    let pause_c = pause.clone();
    let bak_files: Vec<PathBuf> = if backup {
        files.iter().map(|f| processor::backup_path(&f.path)).collect()
    } else {
        Vec::new()
    };
    let destinations: Vec<String> =
        TIMESTAMP_FIELDS.iter().map(|f| f.to_string()).collect();
    let record_destinations = destinations.clone();
    let record_source = source.clone();
    std::thread::spawn(move || {
        let summary = processor::run_batch(
            engine,
            files,
            record_source.clone(),
            destinations,
            backup,
            cancel_c,
            pause_c,
            tx,
        );
        processor::record_job(&summary, &record_source, &record_destinations);
    });
    state.batch = Some(BatchUi {
        rx,
        cancel,
        pause,
        running: true,
        paused: false,
        total: 0,
        index: 0,
        current_name: String::new(),
        completed: 0,
        skipped: 0,
        failed: 0,
        source,
        backup,
        bak_files,
        finished: None,
    });
}

/// Drain scan events without blocking the UI thread. The file list lands
/// immediately; per-file metadata updates follow as the engine reads them.
pub fn poll_scan(state: &mut AppState) {
    let Some(scan) = state.scan.as_mut() else { return };
    if !scan.running {
        return;
    }
    let mut events: Vec<scanner::ScanEvent> = Vec::new();
    while let Ok(event) = scan.rx.try_recv() {
        events.push(event);
    }
    let mut finished = false;
    for event in events {
        match event {
            scanner::ScanEvent::Files { files } => {
                let count = files.len();
                state.files = files;
                state.metas = vec![BTreeMap::new(); count];
                state.metas_ready = vec![false; count];
                state.mismatches = vec![Vec::new(); count];
                state.checked = vec![false; count];
                state.selected = None;
                state.selected_meta = None;
                state.check_all = false;
                if let Some(s) = state.scan.as_mut() {
                    s.found = count;
                }
            }
            scanner::ScanEvent::MetaOne { index, fields } => {
                if index < state.metas.len() {
                    state.metas[index] = fields;
                    state.metas_ready[index] = true;
                    crate::ui::explorer::recompute_row(state, index);
                }
            }
            scanner::ScanEvent::Finished => finished = true,
        }
    }
    if finished {
        if let Some(s) = state.scan.as_mut() {
            s.running = false;
        }
        let total = state.files.len();
        state.toast = Some((format!("Scanned {total} media files."), false));
        state.toast_until = Instant::now() + std::time::Duration::from_secs(4);
    }
}

/// Drain batch events without blocking the UI thread.
pub fn poll_batch(state: &mut AppState) {
    let Some(batch) = state.batch.as_mut() else { return };
    if !batch.running {
        return;
    }
    while let Ok(event) = batch.rx.try_recv() {
        match event {
            BatchEvent::Start { total } => batch.total = total,
            BatchEvent::Current { index, name } => {
                batch.index = index + 1;
                batch.current_name = name;
            }
            BatchEvent::File(result) => match result.status {
                processor::FileStatus::Completed => batch.completed += 1,
                processor::FileStatus::Skipped => batch.skipped += 1,
                processor::FileStatus::Failed => batch.failed += 1,
            },
            BatchEvent::Finished(summary) => {
                batch.running = false;
                batch.paused = false;
                batch.completed = summary.completed;
                batch.skipped = summary.skipped;
                batch.failed = summary.failed;
                batch.finished = Some(summary);
                state.history = processor::load_history();
                if batch.backup && !batch.bak_files.is_empty() {
                    let count = batch.bak_files.len();
                    state.bak_delete = Some((
                        format!("The batch finished. Delete the {count} .bak backup file(s)?"),
                        batch.bak_files.clone(),
                    ));
                }
            }
        }
    }
}
