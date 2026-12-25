//! ExifTool engine — twin of core/engines/exiftool_engine.py.
//!
//! Discovery order: DATA_DIR/tools/exiftool[.exe] then PATH. Batch reads go
//! through chunks of 25 files in one invocation (same as the desktop app);
//! anything missing or unparseable falls back to a per-file read.

use std::path::{Path, PathBuf};
use std::process::Command;

use serde_json::Value;

use crate::config;
use crate::engine::Engine;

const READ_CHUNK: usize = 25;

pub struct ExifToolEngine {
    exe: Option<PathBuf>,
}

fn exe_name() -> &'static str {
    if cfg!(windows) {
        "exiftool.exe"
    } else {
        "exiftool"
    }
}

fn exe_candidates() -> Vec<PathBuf> {
    let mut out = vec![config::data_dir().join("tools").join(exe_name())];
    if let Ok(path) = std::env::var("PATH") {
        for dir in path.split(if cfg!(windows) { ';' } else { ':' }) {
            if dir.is_empty() {
                continue;
            }
            out.push(PathBuf::from(dir).join(exe_name()));
        }
    }
    out
}

fn normalize(path: &Path) -> String {
    path.to_string_lossy().replace('/', "\\").to_lowercase()
}

impl ExifToolEngine {
    pub fn discover() -> Self {
        for candidate in exe_candidates() {
            if candidate.is_file() {
                return ExifToolEngine { exe: Some(candidate) };
            }
        }
        ExifToolEngine { exe: None }
    }

    #[allow(dead_code)]
pub fn exe_path(&self) -> Option<&Path> {
        self.exe.as_deref()
    }

    fn run(&self, args: &[&str]) -> Result<String, String> {
        let exe = self
            .exe
            .as_ref()
            .ok_or_else(|| "ExifTool executable not found".to_string())?;
        let mut cmd = Command::new(exe);
        cmd.args(args);
        if cfg!(windows) {
            use std::os::windows::process::CommandExt;
            cmd.creation_flags(0x08000000); // CREATE_NO_WINDOW
        }
        let output = cmd
            .output()
            .map_err(|err| format!("failed to run exiftool: {err}"))?;
        // ExifTool exits 1 on mere warnings; only real errors fail.
        let stdout = String::from_utf8_lossy(&output.stdout).to_string();
        if !output.status.success() && stdout.trim().is_empty() {
            let stderr = String::from_utf8_lossy(&output.stderr).to_string();
            return Err(stderr.trim().to_string());
        }
        Ok(stdout)
    }
}

impl Engine for ExifToolEngine {
    fn name(&self) -> &'static str {
        crate::engine::EXIFTOOL
    }

    fn label(&self) -> &'static str {
        "ExifTool"
    }

    fn is_available(&self) -> bool {
        self.exe.is_some()
    }

    fn version(&self) -> Option<String> {
        let out = self.run(&["-ver"]).ok()?;
        let text = out.trim();
        if text.is_empty() {
            None
        } else {
            Some(text.to_string())
        }
    }

    fn read_metadata(&self, path: &Path) -> Value {
        match self.run(&["-j", &normalize_path(path)]) {
            Ok(out) => serde_json::from_str::<Value>(&out).unwrap_or(Value::Null),
            Err(_) => Value::Null,
        }
    }

    fn read_metadata_many(&self, paths: &[PathBuf]) -> Vec<Value> {
        let mut results: Vec<Option<Value>> = vec![None; paths.len()];
        let mut start = 0;
        while start < paths.len() {
            let end = (start + READ_CHUNK).min(paths.len());
            let mut args: Vec<String> = vec!["-j".to_string()];
            for path in &paths[start..end] {
                args.push(path.to_string_lossy().to_string());
            }
            let refs: Vec<&str> = args.iter().map(|s| s.as_str()).collect();
            if let Ok(out) = self.run(&refs) {
                if let Ok(Value::Array(items)) = serde_json::from_str::<Value>(&out) {
                    for item in items {
                        let source = item
                            .get("SourceFile")
                            .and_then(Value::as_str)
                            .map(|s| s.replace('/', "\\").to_lowercase())
                            .unwrap_or_default();
                        for (index, path) in paths.iter().enumerate() {
                            if results[index].is_none()
                                && normalize(path) == source
                            {
                                results[index] = Some(item.clone());
                                break;
                            }
                        }
                    }
                }
            }
            start = end;
        }
        for (index, path) in paths.iter().enumerate() {
            if results[index].is_none() {
                results[index] = Some(self.read_metadata(path));
            }
        }
        results.into_iter().map(|value| value.unwrap_or(Value::Null)).collect()
    }

    fn execute_write(
        &self,
        path: &Path,
        changes: &[(String, String)],
    ) -> Result<(), String> {
        let mut args: Vec<String> =
            vec!["-P".into(), "-overwrite_original".into()];
        for (dest, value) in changes {
            args.push(format!("-{dest}={value}"));
        }
        args.push(path.to_string_lossy().to_string());
        let refs: Vec<&str> = args.iter().map(|s| s.as_str()).collect();
        self.run(&refs)?;
        Ok(())
    }
}

fn normalize_path(path: &Path) -> String {
    path.to_string_lossy().to_string()
}