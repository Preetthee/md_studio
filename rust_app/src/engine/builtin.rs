//! Built-in engine — pure Rust, zero executables.
//!
//! Covers the MP4/MOV/M4V family (in-place mvhd/mdhd timestamp patches with
//! the same tag mapping the Python engine pinned against ExifTool) and JPEG
//! (in-place EXIF date-slot patches). PNG/HEIC report honest unsupported
//! errors; ExifTool stays the default engine on desktop for those.

use std::path::Path;
use std::time::SystemTime;

use chrono::{Datelike, NaiveDateTime, TimeZone, Utc};
use serde_json::{Map, Value};

use crate::engine::Engine;
use crate::metadata;

const MP4_EXTENSIONS: &[&str] = &[".mp4", ".mov", ".m4v"];
const JPEG_EXTENSIONS: &[&str] = &[".jpg", ".jpeg"];

/// Seconds between the Unix epoch and the QuickTime epoch (1904-01-01).
const QT_EPOCH_OFFSET_SECS: i64 = 2_082_844_800;

// --- byte helpers -----------------------------------------------------------

fn u16be(buf: &[u8], at: usize) -> u16 {
    u16::from_be_bytes([buf[at], buf[at + 1]])
}
fn u32be(buf: &[u8], at: usize) -> u32 {
    u32::from_be_bytes([buf[at], buf[at + 1], buf[at + 2], buf[at + 3]])
}
fn u64be(buf: &[u8], at: usize) -> u64 {
    u64::from_be_bytes([
        buf[at], buf[at + 1], buf[at + 2], buf[at + 3], buf[at + 4],
        buf[at + 5], buf[at + 6], buf[at + 7],
    ])
}
fn u16le(buf: &[u8], at: usize) -> u16 {
    u16::from_le_bytes([buf[at], buf[at + 1]])
}
fn u32le(buf: &[u8], at: usize) -> u32 {
    u32::from_le_bytes([buf[at], buf[at + 1], buf[at + 2], buf[at + 3]])
}

// --- time conversions ---------------------------------------------------------
//
// Wall-clock semantics, same as the Python engine's `_qt_seconds`: naive
// datetimes are taken at face value, so a written value reads back as the
// same string (verification stays self-consistent).

fn qt_to_naive(secs: i64) -> Option<NaiveDateTime> {
    // Stored values are seconds since 1904-01-01; subtract the offset to
    // reach Unix epoch seconds.
    Utc.timestamp_opt(secs - QT_EPOCH_OFFSET_SECS, 0)
        .single()
        .map(|utc| utc.naive_utc())
}

fn naive_to_qt(dt: &NaiveDateTime) -> i64 {
    Utc.from_utc_datetime(dt).timestamp() + QT_EPOCH_OFFSET_SECS
}

// --- MP4 container -----------------------------------------------------------

struct Mp4Box {
    header: usize,
    ty: [u8; 4],
    content: usize,
    size: usize,
}

fn parse_boxes(buf: &[u8], from: usize, limit: usize) -> Vec<Mp4Box> {
    let mut out = Vec::new();
    let mut pos = from;
    while pos + 8 <= limit {
        let size32 = u32be(buf, pos) as usize;
        let (header_size, size) = if size32 == 1 && pos + 16 <= limit {
            (16, u64be(buf, pos + 8) as usize)
        } else {
            (8, size32)
        };
        if size < header_size {
            break;
        }
        out.push(Mp4Box {
            header: pos,
            ty: [buf[pos + 4], buf[pos + 5], buf[pos + 6], buf[pos + 7]],
            content: pos + header_size,
            size,
        });
        if size == 0 {
            break; // open-ended box runs to EOF
        }
        pos += size;
    }
    out
}

fn find_box(buf: &[u8], parent: &Mp4Box, ty: &[u8; 4]) -> Option<Mp4Box> {
    let limit = (parent.header + parent.size).min(buf.len());
    parse_boxes(buf, parent.content, limit)
        .into_iter()
        .find(|b| &b.ty == ty)
}

fn push_qt_date(out: &mut Map<String, Value>, key: &str, secs: i64) {
    if let Some(dt) = qt_to_naive(secs) {
        if dt.year() > 1970 {
            out.insert(key.to_string(), Value::String(metadata::exif_fmt(&dt)));
        }
    }
}

fn read_mp4_dates(buf: &[u8]) -> Map<String, Value> {
    let mut out = Map::new();
    let moov = match parse_boxes(buf, 0, buf.len())
        .into_iter()
        .find(|b| &b.ty == b"moov")
    {
        Some(m) => m,
        None => return out,
    };
    if let Some(mvhd) = find_box(buf, &moov, b"mvhd") {
        let version = buf[mvhd.content];
        // Layout after the box header: version+flags (4 bytes), then the
        // times — creation first, modification second (same as python_engine).
        let (create, modify) = if version == 1 {
            (
                u64be(buf, mvhd.content + 4) as i64,
                u64be(buf, mvhd.content + 12) as i64,
            )
        } else {
            (
                u32be(buf, mvhd.content + 4) as i64,
                u32be(buf, mvhd.content + 8) as i64,
            )
        };
        push_qt_date(&mut out, "CreateDate", create);
        push_qt_date(&mut out, "ModifyDate", modify);
    }
    if let Some(trak) = find_box(buf, &moov, b"trak") {
        if let Some(mdhd) = find_box(buf, &trak, b"mdhd") {
            let version = buf[mdhd.content];
            let create = if version == 1 {
                u64be(buf, mdhd.content + 4) as i64
            } else {
                u32be(buf, mdhd.content + 4) as i64
            };
            push_qt_date(&mut out, "MediaCreateDate", create);
        }
    }
    // DateTimeOriginal has no native home in MP4: alias of movie creation,
    // exactly like the Python engine (verification stays self-consistent).
    if let Some(create) = out.get("CreateDate").and_then(Value::as_str) {
        out.insert(
            "DateTimeOriginal".to_string(),
            Value::String(create.to_string()),
        );
    }
    out
}

fn write_mp4(buf: &mut [u8], changes: &[(String, String)]) -> Result<(), String> {
    let moov = parse_boxes(buf, 0, buf.len())
        .into_iter()
        .find(|b| &b.ty == b"moov")
        .ok_or_else(|| "Cannot parse the MP4 container (no moov)".to_string())?;
    let mvhd = find_box(buf, &moov, b"mvhd")
        .ok_or_else(|| "Cannot parse the MP4 container (no mvhd)".to_string())?;
    let version = buf[mvhd.content];

    if let Some((_, value)) =
        changes.iter().find(|(t, _)| t == "CreateDate" || t == "DateTimeOriginal")
    {
        let secs = parse_qt_value(value)?;
        if version == 1 {
            buf[mvhd.content + 4..mvhd.content + 12]
                .copy_from_slice(&(secs as u64).to_be_bytes());
        } else {
            buf[mvhd.content + 4..mvhd.content + 8]
                .copy_from_slice(&(secs as u32).to_be_bytes());
        }
    }
    if let Some((_, value)) = changes.iter().find(|(t, _)| t == "ModifyDate") {
        let secs = parse_qt_value(value)?;
        if version == 1 {
            buf[mvhd.content + 12..mvhd.content + 20]
                .copy_from_slice(&(secs as u64).to_be_bytes());
        } else {
            buf[mvhd.content + 8..mvhd.content + 12]
                .copy_from_slice(&(secs as u32).to_be_bytes());
        }
    }
    if changes.iter().any(|(t, _)| t.starts_with("Media")) {
        let (_, value) = changes
            .iter()
            .find(|(t, _)| t.starts_with("Media"))
            .ok_or_else(|| "no media change".to_string())?;
        let secs = parse_qt_value(value)?;
        let trak = find_box(buf, &moov, b"trak")
            .ok_or_else(|| "No trak box to patch".to_string())?;
        let mdhd = find_box(buf, &trak, b"mdhd")
            .ok_or_else(|| "No mdhd box to patch".to_string())?;
        let version = buf[mdhd.content];
        if version == 1 {
            buf[mdhd.content + 4..mdhd.content + 12]
                .copy_from_slice(&(secs as u64).to_be_bytes());
        } else {
            buf[mdhd.content + 4..mdhd.content + 8]
                .copy_from_slice(&(secs as u32).to_be_bytes());
        }
    }
    Ok(())
}

fn parse_qt_value(value: &str) -> Result<i64, String> {
    let dt = metadata::parse_exif(value)
        .ok_or_else(|| format!("Unparseable date: {value}"))?;
    Ok(naive_to_qt(&dt))
}

// --- JPEG / TIFF -------------------------------------------------------------

fn find_exif_tiff(buf: &[u8]) -> Option<usize> {
    let mut pos = 2usize;
    while pos + 4 <= buf.len() {
        if buf[pos] != 0xFF {
            pos += 1;
            continue;
        }
        let marker = buf[pos + 1];
        let length = u16be(buf, pos + 2) as usize;
        match marker {
            0x00 | 0x01..=0x0F => {
                pos += 1;
                continue;
            }
            0xD8 | 0xD9 | 0xDA => return None,
            _ => {}
        }
        if marker == 0xE1 && length >= 8 && buf[pos + 4..pos + 10] == *b"Exif\0\0" {
            return Some(pos + 10);
        }
        pos += 2 + length;
    }
    None
}

struct TiffEntry {
    tag: u16,
    kind: u16,
    count: u32,
    data_at: usize, // absolute position of the value bytes
}

fn ifd_entries(buf: &[u8], tiff: usize, offset: usize, little: bool) -> Vec<TiffEntry> {
    let read16 = |at: usize| -> u16 {
        if little { u16le(buf, at) } else { u16be(buf, at) }
    };
    let read32 = |at: usize| -> u32 {
        if little { u32le(buf, at) } else { u32be(buf, at) }
    };
    let count = read16(offset) as usize;
    let mut out = Vec::new();
    for i in 0..count {
        let at = offset + 2 + i * 12;
        if at + 12 > buf.len() {
            break;
        }
        let tag = read16(at);
        let kind = read16(at + 2);
        let count = read32(at + 4);
        let raw = read32(at + 8);
        let data_at = if kind == 2 && (count as usize) <= 4 {
            at + 8
        } else {
            tiff + raw as usize
        };
        out.push(TiffEntry { tag, kind, count, data_at });
    }
    out
}

fn ascii_at(buf: &[u8], at: usize, count: usize) -> String {
    let end = (at + count).min(buf.len());
    String::from_utf8_lossy(&buf[at..end])
        .trim_matches('\0')
        .trim()
        .to_string()
}

fn tag_to_field(tag: u16) -> Option<&'static str> {
    match tag {
        0x0132 => Some("ModifyDate"),   // IFD0
        0x9003 => Some("DateTimeOriginal"), // Exif sub-IFD
        0x9004 => Some("CreateDate"),   // Exif sub-IFD
        _ => None,
    }
}

fn field_to_tag(field: &str) -> Option<u16> {
    match field {
        "ModifyDate" => Some(0x0132),
        "DateTimeOriginal" => Some(0x9003),
        "CreateDate" => Some(0x9004),
        _ => None,
    }
}

fn read_tiff_dates(buf: &[u8], tiff: usize) -> Map<String, Value> {
    let little = buf[tiff] == 0x49; // "II"
    let mut out = Map::new();
    let read32 = |at: usize| -> u32 {
        if little { u32le(buf, at) } else { u32be(buf, at) }
    };
    let ifd0 = read32(tiff + 4) as usize;
    let mut exif_offset: Option<usize> = None;
    for entry in ifd_entries(buf, tiff, ifd0, little) {
        if entry.tag == 0x8769 {
            exif_offset = Some(tiff + read32(entry.data_at) as usize);
        } else if entry.kind == 2 {
            if let Some(field) = tag_to_field(entry.tag) {
                let text = ascii_at(buf, entry.data_at, entry.count as usize);
                if !text.is_empty() {
                    out.insert(field.to_string(), Value::String(text));
                }
            }
        }
    }
    if let Some(offset) = exif_offset {
        for entry in ifd_entries(buf, tiff, offset, little) {
            if entry.kind == 2 {
                if let Some(field) = tag_to_field(entry.tag) {
                    let text = ascii_at(buf, entry.data_at, entry.count as usize);
                    if !text.is_empty() {
                        out.insert(field.to_string(), Value::String(text));
                    }
                }
            }
        }
    }
    out
}

fn write_jpeg(buf: &mut [u8], changes: &[(String, String)]) -> Result<(), String> {
    let tiff = find_exif_tiff(buf)
        .ok_or_else(|| "No Exif segment in this JPEG".to_string())?;
    let little = buf[tiff] == 0x49;
    let read32 = |at: usize| -> u32 {
        if little { u32le(buf, at) } else { u32be(buf, at) }
    };
    let ifd0 = read32(tiff + 4) as usize;
    let mut exif_offset: Option<usize> = None;
    for entry in ifd_entries(buf, tiff, ifd0, little) {
        if entry.tag == 0x8769 {
            exif_offset = Some(tiff + read32(entry.data_at) as usize);
        }
    }
    for (field, value) in changes {
        let tag = field_to_tag(field)
            .ok_or_else(|| format!("Unsupported destination: {field}"))?;
        let in_subifd = tag == 0x9003 || tag == 0x9004;
        let offset = match (in_subifd, exif_offset) {
            (true, Some(offset)) => offset,
            (true, None) => continue, // no Exif sub-IFD: honest skip below
            _ => ifd0,
        };
        let entries = ifd_entries(buf, tiff, offset, little);
        let entry = entries
            .iter()
            .find(|e| e.tag == tag && e.kind == 2)
            .ok_or_else(|| {
                format!(
                    "{field} has no slot in this file — the built-in engine \
                     patches existing slots only (use ExifTool to add it)"
                )
            })?;
        if entry.count < 20 {
            return Err(format!(
                "{field} slot is too small ({} bytes) — use ExifTool to widen it",
                entry.count
            ));
        }
        let bytes = value.as_bytes();
        if bytes.len() + 1 > entry.count as usize {
            return Err(format!("{field} value does not fit its slot"));
        }
        buf[entry.data_at..entry.data_at + bytes.len()]
            .copy_from_slice(bytes);
        buf[entry.data_at + bytes.len()] = 0;
    }
    Ok(())
}

// --- engine -------------------------------------------------------------------

pub struct BuiltinEngine;

fn preserve_mtime(path: &Path, before: SystemTime) {
    let times = std::fs::FileTimes::new()
        .set_accessed(before)
        .set_modified(before);
    let _ = std::fs::set_times(path, times);
}

impl Engine for BuiltinEngine {
    fn name(&self) -> &'static str {
        crate::engine::BUILTIN
    }

    fn label(&self) -> &'static str {
        "Rust (built-in)"
    }

    fn is_available(&self) -> bool {
        true
    }

    fn version(&self) -> Option<String> {
        Some("built-in".to_string())
    }

    fn read_metadata(&self, path: &Path) -> Value {
        let extension = path
            .extension()
            .map(|e| format!(".{}", e.to_string_lossy().to_lowercase()))
            .unwrap_or_default();
        let buf = match std::fs::read(path) {
            Ok(buf) => buf,
            Err(_) => return Value::Null,
        };
        if MP4_EXTENSIONS.contains(&extension.as_str()) {
            Value::Object(read_mp4_dates(&buf))
        } else if JPEG_EXTENSIONS.contains(&extension.as_str()) {
            match find_exif_tiff(&buf) {
                Some(tiff) => Value::Object(read_tiff_dates(&buf, tiff)),
                None => Value::Null,
            }
        } else {
            Value::Null
        }
    }

    fn execute_write(
        &self,
        path: &Path,
        changes: &[(String, String)],
    ) -> Result<(), String> {
        let extension = path
            .extension()
            .map(|e| format!(".{}", e.to_string_lossy().to_lowercase()))
            .unwrap_or_default();
        let before = std::fs::metadata(path)
            .and_then(|m| m.modified())
            .unwrap_or_else(|_| SystemTime::now());
        let mut buf = std::fs::read(path)
            .map_err(|err| format!("read failed: {err}"))?;
        if MP4_EXTENSIONS.contains(&extension.as_str()) {
            write_mp4(&mut buf, changes)?;
        } else if JPEG_EXTENSIONS.contains(&extension.as_str()) {
            write_jpeg(&mut buf, changes)?;
        } else {
            return Err(format!(
                "Unsupported format {extension} for the built-in engine \
                 (use ExifTool)"
            ));
        }
        std::fs::write(path, &buf)
            .map_err(|err| format!("write failed: {err}"))?;
        preserve_mtime(path, before);
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn box_of(ty: &[u8; 4], content: Vec<u8>) -> Vec<u8> {
        let mut out = (8 + content.len() as u32).to_be_bytes().to_vec();
        out.extend_from_slice(ty);
        out.extend_from_slice(&content);
        out
    }

    /// Minimal MP4: moov -> mvhd (version 0), creation 2020-01-02 03:04:05
    /// local, modification one hour later.
    fn minimal_mp4() -> Vec<u8> {
        let create_local = chrono::NaiveDate::from_ymd_opt(2020, 1, 2)
            .unwrap()
            .and_hms_opt(3, 4, 5)
            .unwrap();
        let modify_local = create_local + chrono::Duration::hours(1);
        let mut mvhd_content = vec![0u8, 0, 0, 0]; // version 0 + flags
        mvhd_content
            .extend_from_slice(&(naive_to_qt(&create_local) as u32).to_be_bytes());
        mvhd_content
            .extend_from_slice(&(naive_to_qt(&modify_local) as u32).to_be_bytes());
        mvhd_content.extend_from_slice(&(1000u32).to_be_bytes()); // timescale
        mvhd_content.extend_from_slice(&0u32.to_be_bytes()); // duration
        let mvhd = box_of(b"mvhd", mvhd_content);
        box_of(b"moov", mvhd)
    }

    #[test]
    fn mp4_read_round_trip() {
        let engine = BuiltinEngine;
        let dir = std::env::temp_dir().join("md_studio_rs_test_mp4");
        let _ = std::fs::create_dir_all(&dir);
        let path = dir.join("sample.mp4");
        std::fs::write(&path, minimal_mp4()).unwrap();

        let meta = engine.read_metadata(&path);
        let fields = metadata::get_timestamp_fields(&meta);
        assert!(fields.contains_key("CreateDate"));
        assert!(fields.contains_key("ModifyDate"));
        assert_eq!(fields["CreateDate"], "2020:01:02 03:04:05");

        // Patch CreateDate forward by one day and verify.
        let new_value = "2020:01:03 03:04:05".to_string();
        engine
            .execute_write(&path, &[("CreateDate".to_string(), new_value)])
            .unwrap();
        let after = metadata::get_timestamp_fields(&engine.read_metadata(&path));
        assert_eq!(after["CreateDate"], "2020:01:03 03:04:05");
        assert_eq!(after["ModifyDate"], fields["ModifyDate"]); // untouched
        let _ = std::fs::remove_dir_all(&dir);
    }
}