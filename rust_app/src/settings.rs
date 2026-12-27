//! Persistent settings — twin of utils/settings.py.

use serde::{Deserialize, Serialize};

use crate::config;

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct Settings {
    pub metadata_engine: String,
    pub backup_before_write: bool,
    pub recursive_scan: bool,
    /// "dark" or "light" — same appearance setting as utils/settings.py.
    #[serde(default = "default_appearance")]
    pub appearance: String,
    /// "list" or "grid" — Explorer view mode, mirroring config.py's
    /// EXPLORER_VIEWS / EXPLORER_VIEW_DEFAULT.
    #[serde(default = "default_explorer_view")]
    pub explorer_view: String,
}

fn default_appearance() -> String {
    "dark".to_string()
}

fn default_explorer_view() -> String {
    "list".to_string()
}

impl Default for Settings {
    fn default() -> Self {
        Settings {
            metadata_engine: "exiftool".to_string(),
            backup_before_write: true,
            recursive_scan: false,
            appearance: "dark".to_string(),
            explorer_view: "list".to_string(),
        }
    }
}

/// Per-key validation after deserialization — the Rust twin of
/// utils/settings.py's `load_settings`, which lets defaults win over
/// anything invalid instead of erroring.
fn validate(settings: &mut Settings) {
    if settings.appearance != "dark" && settings.appearance != "light" {
        settings.appearance = "dark".to_string();
    }
    if settings.explorer_view != "list" && settings.explorer_view != "grid" {
        settings.explorer_view = "list".to_string();
    }
}

pub fn settings_path() -> std::path::PathBuf {
    config::data_dir().join("settings.json")
}

pub fn load_settings() -> (Settings, std::path::PathBuf) {
    let path = settings_path();
    let mut settings = std::fs::read_to_string(&path)
        .ok()
        .and_then(|text| serde_json::from_str::<Settings>(&text).ok())
        .unwrap_or_default();
    validate(&mut settings);
    (settings, path)
}

pub fn save_settings(settings: &Settings) {
    let path = settings_path();
    if let Some(parent) = path.parent() {
        let _ = std::fs::create_dir_all(parent);
    }
    if let Ok(text) = serde_json::to_string_pretty(settings) {
        let _ = std::fs::write(path, text);
    }
}