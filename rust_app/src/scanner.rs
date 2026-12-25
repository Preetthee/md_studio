//! Folder scanning — the Rust twin of core/scanner.py.

use std::path::{Path, PathBuf};
use std::sync::mpsc::Sender;
use std::time::SystemTime;

use chrono::{DateTime, NaiveDateTime, Utc};
use serde::{Deserialize, Serialize };

use crate::config;
use crate::engine::Engine;
use crate::metadata;

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct FileInfo {
    pub path: PathBuf,
    pub name: String,
    pub size_bytes: u64,
    pub file_modify_date: NaiveDateTime,
    pub file_create_date: NaiveDateTime,
    pub extension: String,
    pub kind: String,
}

fn to_naive(t: SystemTime) -> NaiveDateTime {
    DateTime::<Utc>::from(t).naive_local()
}

pub fn get_file_information(path: &Path) -> Option<FileInfo> {
    let meta = std::fs::metadata(path).ok()?;
    let name = path.file_name()?.to_string_lossy().to_string();
    let extension = path
        .extension()
        .map(|e| format!(".{}", e.to_string_lossy().to_lowercase()))
        .unwrap_or_default();
    let modify = to_naive(meta.modified().ok()?);
    // Creation time where the platform provides it; fall back to modified.
    let create = meta
        .created()
        .map(to_naive)
        .unwrap_or(modify);
    let kind = config::kind_for(&extension).to_string();
    Some(FileInfo {
        path: path.to_path_buf(),
        name,
        size_bytes: meta.len(),
        file_modify_date: modify,
        file_create_date: create,
        extension,
        kind,
    })
}

#[allow(dead_code)]
pub fn filter_media_files(paths: Vec<PathBuf>) -> Vec<FileInfo> {
    let mut out: Vec<FileInfo> = paths
        .into_iter()
        .filter_map(|p| {
            let info = get_file_information(&p)?;
            if config::SUPPORTED_EXTENSIONS.contains(&info.extension.as_str()) {
                Some(info)
            } else {
                None
            }
        })
        .collect();
    out.sort_by(|a, b| a.name.to_lowercase().cmp(&b.name.to_lowercase()));
    out
}

#[allow(dead_code)]
pub fn scan_directory(path: &Path, recursive: bool) -> Vec<FileInfo> {
    let mut hits: Vec<PathBuf> = Vec::new();
    if recursive {
        let walker = walkdir::WalkDir::new(path)
            .follow_links(false)
            .into_iter()
            .filter_entry(|entry| {
                entry.depth() == 0 || entry.file_type().is_dir()
            });
        for entry in walker.flatten() {
            if entry.file_type().is_file() {
                hits.push(entry.path().to_path_buf());
            }
        }
    } else if let Ok(entries) = std::fs::read_dir(path) {
        for entry in entries.flatten() {
            let p = entry.path();
            if p.is_file() {
                hits.push(p);
            }
        }
    }
    filter_media_files(hits)
}

/// Progress events for the background scan thread.
pub enum ScanEvent {
    /// The directory walk finished; hand over the file list immediately so
    /// the UI can show rows before any metadata is read.
    Files { files: Vec<FileInfo> },
    /// One file's metadata arrived (by index into the file list).
    MetaOne {
        index: usize,
        fields: std::collections::BTreeMap<String, String>,
    },
    /// Every metadata read finished.
    Finished,
}

const META_CHUNK: usize = 25;

/// Full scan pipeline for the background thread: walk → filter → sort →
/// stream the file list → batched metadata reads, one event per file.
pub fn scan_pipeline(
    dir: &Path,
    recursive: bool,
    engine: &dyn Engine,
    tx: Sender<ScanEvent>,
) {
    let mut files: Vec<FileInfo> = Vec::new();
    if recursive {
        let walker = walkdir::WalkDir::new(dir)
            .follow_links(false)
            .into_iter()
            .filter_entry(|entry| {
                entry.depth() == 0 || entry.file_type().is_dir()
            });
        for entry in walker.flatten() {
            if !entry.file_type().is_file() {
                continue;
            }
            if let Some(info) = get_file_information(entry.path()) {
                if config::SUPPORTED_EXTENSIONS
                    .contains(&info.extension.as_str())
                {
                    files.push(info);
                }
            }
        }
    } else if let Ok(entries) = std::fs::read_dir(dir) {
        for entry in entries.flatten() {
            let p = entry.path();
            if !p.is_file() {
                continue;
            }
            if let Some(info) = get_file_information(&p) {
                if config::SUPPORTED_EXTENSIONS
                    .contains(&info.extension.as_str())
                {
                    files.push(info);
                }
            }
        }
    }
    files.sort_by(|a, b| a.name.to_lowercase().cmp(&b.name.to_lowercase()));
    // Show the list right away — metadata streams in afterwards.
    let _ = tx.send(ScanEvent::Files { files: files.clone() });

    let paths: Vec<PathBuf> = files.iter().map(|f| f.path.clone()).collect();
    let total = paths.len();
    let mut start = 0;
    while start < total {
        let end = (start + META_CHUNK).min(total);
        let values = engine.read_metadata_many(&paths[start..end]);
        for (offset, value) in values.into_iter().enumerate() {
            let _ = tx.send(ScanEvent::MetaOne {
                index: start + offset,
                fields: metadata::get_timestamp_fields(&value),
            });
        }
        start = end;
    }
    let _ = tx.send(ScanEvent::Finished);
}