//! Timestamp normalization and comparison — twin of core/metadata.py.

use std::collections::BTreeMap;

use chrono::{DateTime, NaiveDateTime};
use serde_json::Value;

pub const TIMESTAMP_FIELDS: [&str; 4] =
    ["DateTimeOriginal", "CreateDate", "ModifyDate", "MediaCreateDate"];

/// Exif-style storage format used by every engine ("YYYY:MM:DD HH:MM:SS").
pub fn exif_fmt(dt: &NaiveDateTime) -> String {
    dt.format("%Y:%m:%d %H:%M:%S").to_string()
}

/// Display format used by the UI.
pub fn fmt(dt: &NaiveDateTime) -> String {
    dt.format("%Y-%m-%d %H:%M:%S").to_string()
}

/// Parse an Exif-style timestamp. ExifTool may append a timezone offset
/// ("2024:05:10 13:22:11+02:00"); both sides are local wall-clock times, so
/// the offset is stripped before comparison — same as core/metadata.py.
pub fn parse_exif(value: &str) -> Option<NaiveDateTime> {
    let text = value.trim();
    if let Ok(dt) = DateTime::parse_from_str(text, "%Y:%m:%d %H:%M:%S%:z") {
        return Some(dt.naive_local());
    }
    NaiveDateTime::parse_from_str(text, "%Y:%m:%d %H:%M:%S").ok()
}

/// Compare two embedded/filesystem timestamps with the same <=1s tolerance
/// the desktop app uses (filesystem truncation vs exiftool rounding).
pub fn dates_equal(a: &NaiveDateTime, b: &NaiveDateTime) -> bool {
    (*a - *b).num_seconds().abs() <= 1
}

/// Pull the four canonical timestamp fields out of a flat `-json` object.
/// Missing values are absent (never invented), matching the desktop app.
pub fn get_timestamp_fields(meta: &Value) -> BTreeMap<String, String> {
    let mut out = BTreeMap::new();
    let obj = match meta {
        Value::Object(map) => map,
        _ => return out,
    };
    for field in TIMESTAMP_FIELDS.iter() {
        if let Some(Value::String(text)) = obj.get(*field) {
            let trimmed = text.trim();
            if !trimmed.is_empty() {
                out.insert(field.to_string(), trimmed.to_string());
            }
        }
    }
    out
}