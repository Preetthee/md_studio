//! App-wide constants and palette — the Rust twin of config.py.
//!
//! Naming rule (project-wide): docs/comments say "Preetthee", never "owner".
//! Version lives in the crate manifest only (no hardcoded version string in
//! app code beyond `env!("CARGO_PKG_VERSION")`).

use std::path::PathBuf;

pub const APP_NAME: &str = "MD Studio (Rust)";
pub const APP_VERSION: &str = env!("CARGO_PKG_VERSION");

pub const SUPPORTED_EXTENSIONS: &[&str] = &[
    ".jpg", ".jpeg", ".png", ".heic", ".heif", ".bmp", ".tif", ".tiff",
    ".webp", ".mp4", ".mov", ".m4v", ".mkv", ".avi", ".mts", ".3gp",
];

const VIDEO_EXTENSIONS: &[&str] =
    &[".mp4", ".mov", ".m4v", ".mkv", ".avi", ".mts", ".3gp"];

/// Extensions the `image` crate can decode into grid thumbnails; anything
/// else (HEIC, videos, ...) falls back to the kind icon instead of failing —
/// the twin of file_browser.py's THUMBNAILABLE_EXTENSIONS.
pub const THUMBNAILABLE_EXTENSIONS: &[&str] = &[
    ".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff", ".webp", ".gif",
];

pub fn kind_for(extension: &str) -> &'static str {
    if VIDEO_EXTENSIONS.contains(&extension) {
        "video"
    } else {
        "image"
    }
}

/// Kind → glyph fallback shown on grid tiles when no thumbnail is available
/// (mirrors config.py's MEDIA_ICONS).
pub const MEDIA_ICONS: [(&str, &str); 3] = [
    ("image", "\u{1f5bc}"), // 🖼
    ("video", "\u{1f3ac}"), // 🎬
    ("other", "\u{1f4c4}"), // 📄
];

pub fn media_icon(kind: &str) -> &'static str {
    MEDIA_ICONS
        .iter()
        .find(|(k, _)| *k == kind)
        .map(|(_, glyph)| *glyph)
        .unwrap_or("📄")
}

/// Charcoal & Amber palette — same semantic roles as the desktop app.
/// Colours are 0xRRGGBB integers, fed to `gpui::rgb` at the call sites so
/// this module stays free of UI-framework types. The dark theme is the
/// Preetthee-approved "Charcoal & Amber"; the light theme mirrors the same
/// semantic roles with adjusted contrast (warm neutrals, darker amber) —
/// identical values to config.py's DARK_PALETTE / LIGHT_PALETTE.
#[derive(Clone, Copy, Debug)]
pub struct Palette {
    pub bg: u32,
    pub sidebar: u32,
    pub card: u32,
    pub border: u32,
    pub accent: u32,
    pub accent_hover: u32,
    pub hover_bg: u32,
    pub text: u32,
    pub text_muted: u32,
    pub green: u32,
    pub yellow: u32,
    pub red: u32,
    pub warn_bg: u32,
    pub on_accent: u32,
}

pub fn dark_palette() -> Palette {
    Palette {
        bg: 0x17181c,
        sidebar: 0x101114,
        card: 0x212228,
        border: 0x32343d,
        accent: 0xf0a500,
        accent_hover: 0xcf8e00,
        hover_bg: 0x2a2b33,
        text: 0xe8e8ea,
        text_muted: 0x9497a0,
        green: 0x43d17c,
        yellow: 0xf5c542,
        red: 0xef6a5f,
        warn_bg: 0x3a3014,
        on_accent: 0x161719,
    }
}

pub fn light_palette() -> Palette {
    Palette {
        bg: 0xf7f5f1,
        sidebar: 0xe9e5de,
        card: 0xffffff,
        border: 0xd8d2c9,
        accent: 0xb45309,
        accent_hover: 0x92400e,
        hover_bg: 0xefe9e0,
        text: 0x26211c,
        text_muted: 0x6d6459,
        green: 0x15803d,
        yellow: 0xa16207,
        red: 0xb91c1c,
        warn_bg: 0xfdf3d0,
        on_accent: 0xffffff,
    }
}

// Active theme: 0 = dark, 1 = light. Set from settings at startup and when
// the user switches on the Settings page; every `palette()` call site picks
// the new colours up on the next repaint.
static THEME_LIGHT: std::sync::atomic::AtomicBool = std::sync::atomic::AtomicBool::new(false);

pub fn set_theme(name: &str) {
    let light = name == "light";
    THEME_LIGHT.store(light, std::sync::atomic::Ordering::Relaxed);
}

pub fn palette() -> Palette {
    if THEME_LIGHT.load(std::sync::atomic::Ordering::Relaxed) {
        light_palette()
    } else {
        dark_palette()
    }
}

pub fn exe_dir() -> PathBuf {
    std::env::current_exe()
        .ok()
        .and_then(|p| p.parent().map(|q| q.to_path_buf()))
        .unwrap_or_else(|| PathBuf::from("."))
}

/// Data directory with the installed-Windows fallback (mirrors the desktop
/// app's `_data_dir`: write-probe the exe dir, else %LOCALAPPDATA%).
pub fn data_dir() -> PathBuf {
    let exe = exe_dir();
    if write_probe(&exe) {
        return exe.join("data");
    }
    let local = std::env::var_os("LOCALAPPDATA")
        .map(PathBuf::from)
        .unwrap_or_else(|| PathBuf::from("."));
    local.join("MD Studio Rust")
}

fn write_probe(dir: &std::path::Path) -> bool {
    let probe = dir.join(".mds_write_probe");
    if std::fs::write(&probe, b"").is_ok() {
        let _ = std::fs::remove_file(&probe);
        return true;
    }
    false
}