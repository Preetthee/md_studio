//! Batch planning and execution — twin of core/processor.py plus the job
//! history from utils/logger.py.

use std::collections::BTreeMap;
use std::fs;
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::mpsc::Sender;
use std::sync::Arc;
use std::time::{Instant, SystemTime};

use serde::{Deserialize, Serialize};

use crate::config;
use crate::engine::{Engine, unwritable_tags};
use crate::metadata;
use crate::scanner::FileInfo;

pub const FILE_MODIFY_SOURCE: &str = "FileModifyDate (filesystem)";
pub const FILE_CREATE_SOURCE: &str = "FileCreateDate (filesystem)";
pub const SOURCE_OPTIONS: [&str; 2] = [FILE_MODIFY_SOURCE, FILE_CREATE_SOURCE];

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct PlannedChange {
    pub tag: String,
    pub old: Option<String>,
    pub new: String,
}

/// Resolve the plan for one file: destinations minus no-ops and formats that
/// have no home for the tag. `source` is a filesystem source
/// (FILE_MODIFY_SOURCE / FILE_CREATE_SOURCE) or an embedded field name —
/// same options as the desktop app's Monitor page. Returns the changes plus
/// a skip reason when an embedded source has no value in this file
/// (core/processor.py semantics: the file is skipped, never failed).
pub fn build_plan(
    info: &FileInfo,
    embedded: &BTreeMap<String, String>,
    source: &str,
    destinations: &[String],
) -> (Vec<PlannedChange>, Option<String>) {
    let blocked = unwritable_tags(&info.extension);
    let new_dt = if source == FILE_MODIFY_SOURCE {
        info.file_modify_date
    } else if source == FILE_CREATE_SOURCE {
        info.file_create_date
    } else {
        match embedded.get(source).and_then(|text| metadata::parse_exif(text)) {
            Some(dt) => dt,
            None => {
                return (
                    Vec::new(),
                    Some(format!("Source '{source}' has no value in this file.")),
                );
            }
        }
    };
    let mut out = Vec::new();
    for dest in destinations {
        if blocked.contains(&dest.as_str()) {
            continue;
        }
        let old = embedded.get(dest).cloned();
        if let Some(old_text) = &old {
            if let Some(old_dt) = metadata::parse_exif(old_text) {
                if metadata::dates_equal(&old_dt, &new_dt) {
                    continue; // rerun no-op, same <=1s tolerance as desktop
                }
            }
        }
        out.push(PlannedChange {
            tag: dest.clone(),
            old,
            new: metadata::exif_fmt(&new_dt),
        });
    }
    (out, None)
}

#[allow(dead_code)]
pub fn command_preview(changes: &[PlannedChange]) -> String {
    changes
        .iter()
        .map(|c| format!("-{}={}", c.tag, c.new))
        .collect::<Vec<_>>()
        .join(" ")
}

#[derive(Clone, Copy, Debug, PartialEq, Serialize, Deserialize)]
pub enum FileStatus {
    Completed,
    Skipped,
    Failed,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct FileResult {
    pub name: String,
    pub status: FileStatus,
    pub message: String,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct BatchSummary {
    pub completed: usize,
    pub skipped: usize,
    pub failed: usize,
    pub elapsed_secs: u64,
    pub cancelled: bool,
    pub files: Vec<String>,
}

#[derive(Debug)]
pub enum BatchEvent {
    Start { total: usize },
    Current { index: usize, name: String },
    File(FileResult),
    Finished(BatchSummary),
}

pub fn run_batch(
    engine: Arc<dyn Engine>,
    files: Vec<FileInfo>,
    source: String,
    destinations: Vec<String>,
    backup: bool,
    cancel: Arc<AtomicBool>,
    pause: Arc<AtomicBool>,
    tx: Sender<BatchEvent>,
) -> BatchSummary {
    let started = Instant::now();
    let total = files.len();
    let _ = tx.send(BatchEvent::Start { total });

    let paths: Vec<PathBuf> = files.iter().map(|f| f.path.clone()).collect();
    let metas = engine.read_metadata_many(&paths);

    let mut completed = 0;
    let mut skipped = 0;
    let mut failed = 0;
    let mut names: Vec<String> = Vec::new();
    let mut cancelled = false;

    for (index, info) in files.into_iter().enumerate() {
        if cancel.load(Ordering::Relaxed) {
            cancelled = true;
            break;
        }
        while pause.load(Ordering::Relaxed) && !cancel.load(Ordering::Relaxed) {
            std::thread::sleep(std::time::Duration::from_millis(120));
        }
        let _ = tx.send(BatchEvent::Current {
            index,
            name: info.name.clone(),
        });

        let embedded = metadata::get_timestamp_fields(&metas[index]);
        let (changes, missing) = build_plan(&info, &embedded, &source, &destinations);
        if let Some(reason) = missing {
            skipped += 1;
            names.push(info.name.clone());
            let _ = tx.send(BatchEvent::File(FileResult {
                name: info.name.clone(),
                status: FileStatus::Skipped,
                message: reason,
            }));
            continue;
        }
        if changes.is_empty() {
            skipped += 1;
            names.push(info.name.clone());
            let _ = tx.send(BatchEvent::File(FileResult {
                name: info.name.clone(),
                status: FileStatus::Skipped,
                message: "Destinations already match the source.".to_string(),
            }));
            continue;
        }

        if backup {
            let bak = backup_path(&info.path);
            if !bak.exists() {
                if let Err(err) = make_backup(&info.path, &bak) {
                    failed += 1;
                    names.push(info.name.clone());
                    let _ = tx.send(BatchEvent::File(FileResult {
                        name: info.name.clone(),
                        status: FileStatus::Failed,
                        message: format!("backup failed: {err}"),
                    }));
                    continue;
                }
            }
        }

        let pairs: Vec<(String, String)> =
            changes.iter().map(|c| (c.tag.clone(), c.new.clone())).collect();
        if let Err(err) = engine.execute_write(&info.path, &pairs) {
            failed += 1;
            names.push(info.name.clone());
            let _ = tx.send(BatchEvent::File(FileResult {
                name: info.name.clone(),
                status: FileStatus::Failed,
                message: err,
            }));
            continue;
        }

        let after = metadata::get_timestamp_fields(&engine.read_metadata(&info.path));
        let mut mismatched: Vec<String> = Vec::new();
        for change in &changes {
            let ok = after
                .get(&change.tag)
                .and_then(|text| {
                    let a = metadata::parse_exif(text)?;
                    let b = metadata::parse_exif(&change.new)?;
                    Some(metadata::dates_equal(&a, &b))
                })
                .unwrap_or(false);
            if !ok {
                mismatched.push(change.tag.clone());
            }
        }
        names.push(info.name.clone());
        if mismatched.is_empty() {
            completed += 1;
            let _ = tx.send(BatchEvent::File(FileResult {
                name: info.name.clone(),
                status: FileStatus::Completed,
                message: "verified".to_string(),
            }));
        } else {
            failed += 1;
            let _ = tx.send(BatchEvent::File(FileResult {
                name: info.name.clone(),
                status: FileStatus::Failed,
                message: format!("verification mismatch: {}", mismatched.join(", ")),
            }));
        }
    }

    BatchSummary {
        completed,
        skipped,
        failed,
        elapsed_secs: started.elapsed().as_secs(),
        cancelled,
        files: names,
    }
}

/// Backup naming: full file name plus ".bak" ("photo.jpg" → "photo.jpg.bak"),
/// identical to core/processor.py's `_ensure_backup` so both apps find and
/// restore each other's backups.
pub fn backup_path(path: &Path) -> PathBuf {
    let name = path
        .file_name()
        .map(|n| n.to_string_lossy().to_string())
        .unwrap_or_default();
    path.with_file_name(format!("{name}.bak"))
}

pub fn make_backup(src: &Path, dst: &Path) -> std::io::Result<()> {
    fs::copy(src, dst)?;
    let meta = fs::metadata(src)?;
    let modified = meta.modified().unwrap_or_else(|_| SystemTime::now());
    let accessed = meta.accessed().unwrap_or(modified);
    let times = std::fs::FileTimes::new()
        .set_accessed(accessed)
        .set_modified(modified);
    let _ = std::fs::set_times(dst, times);
    Ok(())
}

// --- restore-backup support (user-requested, twin of core/processor.py) -------

const BAK_SUFFIX: &str = ".bak";

fn extension_supported(base: &Path) -> bool {
    match base.extension() {
        Some(ext) => {
            let lower = format!(".{}", ext.to_string_lossy().to_lowercase());
            config::SUPPORTED_EXTENSIONS.contains(&lower.as_str())
        }
        None => false,
    }
}

/// Locate `.bak` siblings of media files in the given directories.
/// Returns (original, backup) pairs sorted case-insensitively by name,
/// de-duplicated across directories. Unreadable directories contribute
/// nothing rather than raising; a missing original is *not* excluded — the
/// restore path recreates it. Accepts both naming forms: the current
/// "photo.jpg.bak" and the legacy "photo.bak" (whose original extension is
/// resolved by probing the supported extensions).
pub fn find_backups(directories: &[PathBuf]) -> Vec<(PathBuf, PathBuf)> {
    let mut pairs: Vec<(PathBuf, PathBuf)> = Vec::new();
    let mut seen: std::collections::HashSet<String> = std::collections::HashSet::new();
    for directory in directories {
        let entries = match fs::read_dir(directory) {
            Ok(entries) => entries,
            Err(_) => continue,
        };
        for entry in entries.flatten() {
            let path = entry.path();
            let name = path
                .file_name()
                .map(|n| n.to_string_lossy().to_string())
                .unwrap_or_default();
            if !name.to_lowercase().ends_with(BAK_SUFFIX) {
                continue;
            }
            if !entry.file_type().map(|t| t.is_file()).unwrap_or(false) {
                continue;
            }
            let base = directory.join(&name[..name.len() - BAK_SUFFIX.len()]);

            let mut candidates: Vec<PathBuf> = Vec::new();
            if extension_supported(&base) {
                candidates.push(base.clone());
            } else {
                // Legacy "<name>.bak" form: probe supported extensions.
                for supported in config::SUPPORTED_EXTENSIONS.iter() {
                    let mut candidate = base.clone();
                    candidate.set_extension(supported.trim_start_matches('.'));
                    if candidate.exists() {
                        candidates.push(candidate);
                    }
                }
            }

            for original in candidates {
                let key = original.to_string_lossy().to_lowercase();
                if seen.insert(key) {
                    pairs.push((original, path.clone()));
                }
            }
        }
    }
    pairs.sort_by(|a, b| {
        a.0.file_name()
            .map(|n| n.to_string_lossy().to_lowercase())
            .unwrap_or_default()
            .cmp(&b.0.file_name().map(|n| n.to_string_lossy().to_lowercase()).unwrap_or_default())
    });
    pairs
}

#[derive(Debug)]
pub struct RestoreResult {
    pub restored: usize,
    pub recreated: usize,
    pub failed: usize,
    pub errors: Vec<String>,
}

/// Copy every .bak back over its original; never raises. A missing original
/// is recreated from the backup (counted as `recreated`). The backup file
/// itself is left in place so the restore can be repeated; the UI asks
/// whether to delete it afterwards.
pub fn restore_backups(pairs: &[(PathBuf, PathBuf)]) -> RestoreResult {
    let mut result = RestoreResult {
        restored: 0,
        recreated: 0,
        failed: 0,
        errors: Vec::new(),
    };
    for (original, backup) in pairs {
        let missing = !original.exists();
        match fs::copy(backup, original) {
            Ok(_) => {
                // shutil.copy2 semantics: preserve the backup's timestamps.
                if let Ok(meta) = fs::metadata(backup) {
                    let modified = meta.modified().unwrap_or_else(|_| SystemTime::now());
                    let accessed = meta.accessed().unwrap_or(modified);
                    let times = std::fs::FileTimes::new()
                        .set_accessed(accessed)
                        .set_modified(modified);
                    let _ = std::fs::set_times(original, times);
                }
                if missing {
                    result.recreated += 1;
                } else {
                    result.restored += 1;
                }
            }
            Err(err) => {
                result.failed += 1;
                let name = original
                    .file_name()
                    .map(|n| n.to_string_lossy().to_string())
                    .unwrap_or_default();
                result.errors.push(format!("{name}: {err}"));
            }
        }
    }
    result
}

// --- history -------------------------------------------------------------------

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct JobRecord {
    pub finished: String,
    pub source: String,
    pub destinations: Vec<String>,
    pub completed: usize,
    pub skipped: usize,
    pub failed: usize,
    pub elapsed_secs: u64,
    pub cancelled: bool,
    pub files: Vec<String>,
}

const HISTORY_CAP: usize = 100;

pub fn history_path() -> PathBuf {
    config::data_dir().join("history.json")
}

pub fn load_history() -> Vec<JobRecord> {
    fs::read_to_string(history_path())
        .ok()
        .and_then(|text| serde_json::from_str::<Vec<JobRecord>>(&text).ok())
        .unwrap_or_default()
}

pub fn record_job(summary: &BatchSummary, source: &str, destinations: &[String]) {
    let mut jobs = load_history();
    jobs.insert(
        0,
        JobRecord {
            finished: chrono::Local::now().format("%Y-%m-%d %H:%M:%S").to_string(),
            source: source.to_string(),
            destinations: destinations.to_vec(),
            completed: summary.completed,
            skipped: summary.skipped,
            failed: summary.failed,
            elapsed_secs: summary.elapsed_secs,
            cancelled: summary.cancelled,
            files: summary.files.clone(),
        },
    );
    jobs.truncate(HISTORY_CAP);
    if let Ok(text) = serde_json::to_string_pretty(&jobs) {
        if let Some(parent) = history_path().parent() {
            let _ = fs::create_dir_all(parent);
        }
        let _ = fs::write(history_path(), text);
    }
}

pub fn clear_history() {
    let _ = fs::write(history_path(), "[]");
}

pub fn export_report(jobs: &[JobRecord]) -> Result<PathBuf, String> {
    let mut text = String::from("MD Studio (Rust) — batch history report\n");
    for job in jobs {
        text.push_str(&format!(
            "\n{}\n  source: {} -> {}\n  completed {} / skipped {} / failed {} \
             ({}s){}\n  files: {}\n",
            job.finished,
            job.source,
            job.destinations.join(", "),
            job.completed,
            job.skipped,
            job.failed,
            job.elapsed_secs,
            if job.cancelled { " [cancelled]" } else { "" },
            job.files.join(", "),
        ));
    }
    let path = config::data_dir().join("report.txt");
    if let Some(parent) = path.parent() {
        let _ = fs::create_dir_all(parent);
    }
    fs::write(&path, text).map_err(|err| err.to_string())?;
    Ok(path)
}