//! Metadata Editor page — single-file field editing. Mirrors the desktop
//! app: pick a file, edit any of the four timestamp fields, write via the
//! active engine with optional backup, then verify the write.

use std::collections::BTreeMap;

use gpui::{div, px, rgb, prelude::*, ClickEvent, Div, Entity, KeyDownEvent, Window};

use crate::config::palette;
use crate::metadata;
use crate::processor::{backup_path, make_backup};
use crate::state::AppState;
use crate::ui::{card, page_header, toast};
use crate::ui::App;

use super::explorer::button;

pub fn page(state: &mut AppState, entity: Entity<App>) -> Div {
    let p = palette();
    let mut page = div().flex_1().flex_col().overflow_hidden();
    page = page.child(page_header(
        "Metadata Editor",
        "Edit the timestamp fields of one file directly.",
    ));
    if let Some(banner) = toast(state, entity.clone()) {
        page = page.child(banner);
    }

    // --- file picker ---------------------------------------------------------
    let mut open = button("Open file…", p.card, p.text);
    let e = entity.clone();
    open.interactivity().element_id = Some("editor-open".into());
    open.interactivity().on_click(move |_: &ClickEvent, _window: &mut Window, cx: &mut gpui::App| {
        // rfd modal blocks with its own message pump — run it off the
        // dispatch borrow via a spawned task + worker thread.
        let e = e.clone();
        cx.spawn(async move |cx| {
            let picked = std::thread::spawn(move || {
                rfd::FileDialog::new()
                    .set_title("Choose a media file")
                    .add_filter("Media", &["jpg", "jpeg", "png", "heic", "heif", "mp4", "mov", "m4v"])
                    .pick_file()
            })
            .join();
            if let Ok(Some(file)) = picked {
                e.update(cx, |this, cx| {
                    load_file(&mut this.state, file);
                    cx.notify();
                });
            }
        })
        .detach();
    });

    let mut file_row = div().flex().flex_row().items_center().gap_2().child(open);
    if let Some(file) = &state.editor_file {
        file_row = file_row.child(div().text_sm().child(file.display().to_string()));
    }
    let mut children = vec![file_row];

    // Quick pick from the scanned folder, if any.
    if !state.files.is_empty() {
        let names: Vec<(usize, String)> =
            state.files.iter().enumerate().map(|(i, f)| (i, f.name.clone())).collect();
        let mut picks = div().flex().flex_col().gap_1().mt_1();
        for (index, name) in names.into_iter().take(10) {
            let e = entity.clone();
            let path = state.files[index].path.clone();
            let mut pick = div()
                .text_sm()
                .cursor_pointer()
                .text_color(rgb(p.accent))
                .child(name);
            pick.interactivity().element_id = Some(format!("editor-pick-{}", index).into());
            pick.interactivity().on_click(move |_: &ClickEvent, _window: &mut Window, cx: &mut gpui::App| {
                e.update(cx, |this, cx| {
                    load_file(&mut this.state, path.clone());
                    cx.notify();
                });
            });
            picks = picks.child(pick);
        }
        children.push(picks);
    }
    page = page.child(div().child(card(Some("File"), children)));

    if state.editor_file.is_none() {
        page = page.child(div().mt_3().child(card(None, vec![
            div().text_color(rgb(p.text_muted)).child("Open a file to edit its metadata fields."),
        ])));
        return page;
    }

    // --- timestamp fields ----------------------------------------------------
    let mut field_rows = div().flex().flex_col().gap_2();
    for field in metadata::TIMESTAMP_FIELDS.iter() {
        field_rows = field_rows.child(field_row(state, field, &entity));
    }

    let mut children = vec![
        div().text_sm().text_color(rgb(p.text_muted)).child(
            "Format: YYYY:MM:DD HH:MM:SS. Blanks are skipped.",
        ),
        field_rows,
    ];
    if state.settings.backup_before_write {
        children.push(
            div().text_sm().text_color(rgb(p.text_muted))
                .child("A .bak backup will be created before writing (Settings)."),
        );
    }

    let busy = state.batch.as_ref().is_some_and(|b| b.running);
    let mut write = button("Write changes", p.accent, p.on_accent);
    if !busy {
        let e = entity.clone();
        write.interactivity().element_id = Some("editor-write".into());
        write.interactivity().on_click(move |_: &ClickEvent, _window: &mut Window, cx: &mut gpui::App| {
            e.update(cx, |this, cx| {
                let file = this.state.editor_file.clone().unwrap();
                apply_edits(&mut this.state, &file);
                cx.notify();
            });
        });
    }
    children.push(div().mt_1().child(write));
    page = page.child(div().mt_2().child(card(Some("Timestamp fields"), children)));
    page
}

/// One labelled text field. Editing happens through `on_key_down` on the
/// focused div: typed characters are filtered to the timestamp charset and
/// backspace pops.
fn field_row(state: &AppState, field: &&str, entity: &Entity<App>) -> Div {
    let p = palette();
    let embedded = state.editor_meta.get(*field).cloned().unwrap_or_default();
    let value = state
        .editor_edits
        .get(*field)
        .cloned()
        .unwrap_or(embedded);

    let mut row = div().flex().flex_row().items_center().gap_2();
    row = row.child(
        div().w(px(130.0)).text_sm().font_weight(gpui::FontWeight::BOLD)
            .text_color(rgb(p.text_muted)).child(format!("{field}:")),
    );

    let mut field_div = div()
        .w(px(220.0))
        .px_2()
        .py_1()
        .rounded_sm()
        .border_1()
        .border_color(rgb(p.border))
        .bg(rgb(p.bg))
        .text_sm()
        .child(if value.is_empty() { "—".to_string() } else { value });
    let e = entity.clone();
    let field_name = field.to_string();
    field_div.interactivity().element_id = Some(format!("editor-field-{}", field_name).into());
    field_div.interactivity().on_key_down(move |event: &KeyDownEvent, _window: &mut Window, cx: &mut gpui::App| {
        let key = &event.keystroke.key;
        if key == "backspace" {
            e.update(cx, |this, _| {
                if let Some(v) = this.state.editor_edits.get_mut(&field_name) {
                    v.pop();
                }
            });
            return;
        }
        if event.keystroke.modifiers.control || event.keystroke.modifiers.alt {
            return;
        }
        if let Some(ch) = event.keystroke.key_char.clone() {
            if ch.chars().all(|c| c.is_ascii_digit() || c == ':' || c == '-' || c == ' ') {
                e.update(cx, |this, _| {
                    let entry = this.state.editor_edits.entry(field_name.clone()).or_default();
                    entry.push_str(&ch);
                });
            }
        }
    });
    row = row.child(field_div);
    row
}

fn load_file(state: &mut AppState, path: std::path::PathBuf) {
    let meta = metadata::get_timestamp_fields(&state.engine.read_metadata(&path));
    state.editor_file = Some(path);
    state.editor_meta = meta.clone();
    state.editor_edits = meta;
}

fn apply_edits(state: &mut AppState, file: &std::path::Path) {
    let mut changes: Vec<(String, String)> = Vec::new();
    for field in metadata::TIMESTAMP_FIELDS.iter() {
        let new = state.editor_edits.get(*field).cloned().unwrap_or_default();
        let new = new.trim().to_string();
        if new.is_empty() {
            continue;
        }
        let old = state.editor_meta.get(*field).cloned();
        match old.as_deref() {
            Some(old) if old == new => continue,
            _ => {}
        }
        if metadata::parse_exif(&new).is_none() {
            state.toast = Some((format!("{field}: use format YYYY:MM:DD HH:MM:SS."), true));
            state.toast_until = std::time::Instant::now() + std::time::Duration::from_secs(5);
            return;
        }
        changes.push((field.to_string(), new));
    }
    if changes.is_empty() {
        state.toast = Some(("Nothing changed.".to_string(), false));
        state.toast_until = std::time::Instant::now() + std::time::Duration::from_secs(3);
        return;
    }
    if state.settings.backup_before_write {
        let bak = backup_path(file);
        if !bak.exists() {
            if let Err(err) = make_backup(file, &bak) {
                state.toast = Some((format!("Backup failed: {err}"), true));
                state.toast_until = std::time::Instant::now() + std::time::Duration::from_secs(5);
                return;
            }
        }
    }
    match state.engine.execute_write(file, &changes) {
        Ok(()) => {
            // verify by re-reading
            let after = metadata::get_timestamp_fields(&state.engine.read_metadata(file));
            let mut bad = Vec::new();
            for (field, value) in &changes {
                let ok = after.get(field).and_then(|text| {
                    let (a, b) = (metadata::parse_exif(text)?, metadata::parse_exif(value)?);
                    Some(metadata::dates_equal(&a, &b))
                }) == Some(true);
                if !ok {
                    bad.push(field.clone());
                }
            }
            if bad.is_empty() {
                state.editor_meta = after.clone();
                state.editor_edits = after;
                state.toast = Some(("Written and verified.".to_string(), false));
            } else {
                state.toast = Some((format!("Verification mismatch: {}", bad.join(", ")), true));
            }
            state.toast_until = std::time::Instant::now() + std::time::Duration::from_secs(4);
        }
        Err(err) => {
            state.toast = Some((format!("Write failed: {err}"), true));
            state.toast_until = std::time::Instant::now() + std::time::Duration::from_secs(6);
        }
    }
}

// Keep BTreeMap import meaningful even if unused in some builds.
const _UNUSED: () = ();
#[allow(dead_code)]
fn _assert_map(_m: &BTreeMap<String, String>) {}