//! Engine seam — twin of core/engines/__init__.py.
//!
//! Two engines ship: ExifTool (external, default on desktop) and the
//! built-in Rust engine (MP4/MOV/M4V + JPEG, zero executables).

use std::path::Path;
use std::sync::Arc;

use serde_json::Value;

pub mod builtin;
pub mod exiftool;

pub const EXIFTOOL: &str = "exiftool";
pub const BUILTIN: &str = "builtin";

pub const ENGINE_NAMES: [&str; 2] = [EXIFTOOL, BUILTIN];
pub const ENGINE_LABELS: [&str; 2] = ["ExifTool", "Rust (built-in)"];

pub fn engine_label(name: &str) -> &'static str {
    match name {
        EXIFTOOL => "ExifTool",
        _ => "Rust (built-in)",
    }
}

pub trait Engine: Send + Sync {
    fn name(&self) -> &'static str;
    fn label(&self) -> &'static str;
    fn is_available(&self) -> bool;
    fn version(&self) -> Option<String>;
    /// Raw metadata (flat JSON object) or `Value::Null` on failure.
    fn read_metadata(&self, path: &Path) -> Value;
    /// Batched reads; default is a loop, CLI engines override.
    fn read_metadata_many(&self, paths: &[std::path::PathBuf]) -> Vec<Value> {
        paths.iter().map(|p| self.read_metadata(p)).collect()
    }
    /// Apply resolved (destination tag, literal value) writes to one file.
    fn execute_write(
        &self,
        path: &Path,
        changes: &[(String, String)],
    ) -> Result<(), String>;
}

pub fn create_engine(name: &str) -> Arc<dyn Engine> {
    match name {
        BUILTIN => Arc::new(builtin::BuiltinEngine),
        _ => Arc::new(exiftool::ExifToolEngine::discover()),
    }
}

/// Tags the format has no home for (same facts as core/capabilities.py).
pub fn unwritable_tags(extension: &str) -> &'static [&'static str] {
    match extension {
        ".png" | ".jpg" | ".jpeg" | ".heic" | ".heif" => {
            &["MediaCreateDate"]
        }
        _ => &[],
    }
}