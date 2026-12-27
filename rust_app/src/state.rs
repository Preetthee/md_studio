//! Shared application state and the background-thread event plumbing.
//!
//! Scan and batch threads stream events over `mpsc`; a polling task in
//! `main.rs` drains them every 100 ms and mutates the root entity, which
//! repaints the window. Naming rule: "Preetthee", never "owner".

use std::collections::{BTreeMap, HashSet};
use std::path::{Path, PathBuf};
use std::sync::atomic::AtomicBool;
use std::sync::mpsc::{self, Receiver, Sender};
use std::sync::Arc;
use std::time::Instant;

use chrono::NaiveDateTime;
use gpui::RenderImage;
use image::Frame;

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

/// Cache key for a grid thumbnail: file identity plus its modified time, so
/// an edited file regenerates its thumbnail (mirrors file_browser.py's
/// `(path, file_modify_date)` key).
pub type ThumbKey = (PathBuf, NaiveDateTime);

/// Grid-view thumbnail pipeline — the Rust twin of file_browser.py's
/// `_thumb_pending` / `_thumb_cache` / worker. A single worker thread
/// decodes thumbnails off the UI thread; `tx` is kept alive here so the
/// worker's receiver iteration never ends spuriously. `cache` is ordered
/// oldest-first so eviction beyond THUMB_CACHE_LIMIT pops the front.
pub struct ThumbUi {
    tx: Sender<(ThumbKey, PathBuf)>,
    pub rx: Receiver<(ThumbKey, Arc<RenderImage>)>,
    pub pending: HashSet<ThumbKey>,
    pub cache: Vec<(ThumbKey, Arc<RenderImage>)>,
}

/// Thumbnail decode bounds — file_browser.py's THUMB_SIZE.
pub const THUMB_SIZE: (u32, u32) = (128, 84);
/// file_browser.py's THUMB_CACHE_LIMIT.
pub const THUMB_CACHE_LIMIT: usize = 200;

impl ThumbUi {
    pub fn new() -> Self {
        // Two channels: jobs go to the worker, finished thumbnails come back.
        let (job_tx, job_rx) = mpsc::channel::<(ThumbKey, PathBuf)>();
        let (res_tx, res_rx) = mpsc::channel::<(ThumbKey, Arc<RenderImage>)>();
        // The receiver iterates until every job sender drops; the app holds
        // `tx` for its lifetime, so the worker lives with the process
        // (Python's daemon-thread worker has the same lifecycle).
        std::thread::spawn(move || {
            for (key, path) in job_rx.iter() {
                if let Some(image) = make_thumbnail(&path) {
                    let _ = res_tx.send((key, image));
                }
            }
        });
        ThumbUi { tx: job_tx, rx: res_rx, pending: HashSet::new(), cache: Vec::new() }
    }
}

/// Downscale an image to THUMB_SIZE with the `image` crate — the twin of
/// file_browser.py's `_make_thumbnail`. `thumbnail` fits within the bounds
/// preserving aspect ratio, exactly like Pillow's `Image.thumbnail`.
/// Unsupported/undecodable files return None; the tile keeps its icon.
fn make_thumbnail(path: &Path) -> Option<Arc<RenderImage>> {
    let image = image::open(path).ok()?;
    let thumb = image.thumbnail(THUMB_SIZE.0, THUMB_SIZE.1);
    Some(Arc::new(RenderImage::new(vec![Frame::new(thumb.to_rgba8())])))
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
    pub thumbs: ThumbUi,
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
            thumbs: ThumbUi::new(),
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

/// Look up a cached thumbnail for a file (file_browser.py `_thumb_cache`).
pub fn thumb_for(state: &AppState, key: &ThumbKey) -> Option<Arc<RenderImage>> {
    state.thumbs.cache.iter().find(|(k, _)| k == key).map(|(_, img)| img.clone())
}

/// Queue a thumbnail request for a visible tile unless cached or pending —
/// the twin of file_browser.py `_request_thumbnail`. Only image-kind files
/// with a decodable extension are requested; anything else keeps the icon.
pub fn request_thumbnail(state: &mut AppState, info: &FileInfo) {
    if info.kind != "image" || !crate::config::THUMBNAILABLE_EXTENSIONS.contains(&info.extension.as_str()) {
        return;
    }
    let key: ThumbKey = (info.path.clone(), info.file_modify_date);
    if state.thumbs.pending.contains(&key) {
        return;
    }
    if state.thumbs.cache.iter().any(|(k, _)| *k == key) {
        return;
    }
    state.thumbs.pending.insert(key.clone());
    let _ = state.thumbs.tx.send((key, info.path.clone()));
}

/// Drain finished thumbnails into the cache without blocking the UI thread
/// — the twin of file_browser.py `_poll_thumbs`. Tiles pick results up on
/// the next repaint (the shared 100 ms poll loop notifies every frame).
pub fn poll_thumbs(state: &mut AppState) {
    let thumbs = &mut state.thumbs;
    while let Ok((key, image)) = thumbs.rx.try_recv() {
        thumbs.pending.remove(&key);
        thumbs.cache.push((key, image));
        // Bound memory: evict oldest entries beyond the cap.
        while thumbs.cache.len() > THUMB_CACHE_LIMIT {
            thumbs.cache.remove(0);
        }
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
