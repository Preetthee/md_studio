//! File Explorer page — folder scan, mismatch table, metadata preview,
//! and the fix-confirmation flow. Mirrors the desktop app's core page.

use std::sync::Arc;

use gpui::{
    div, img, px, rgb, rgba, prelude::*, uniform_list, ClickEvent, Div, Entity, ObjectFit,
    RenderImage, Window,
};

use crate::config;
use crate::config::palette;
use crate::engine;
use crate::metadata;
use crate::processor;
use crate::scanner;
use crate::state::AppState;
use crate::ui::{card, page_header, progress_bar, spinner_glyph, toast};
use crate::ui::App;

/// Fixed row height for the virtualized file table.
const ROW_H: f32 = 26.0;
const TABLE_H: f32 = 360.0;

// Grid (tile) view geometry — file_browser.py's TILE_WIDTH/TILE_HEIGHT/
// TILE_GAP/THUMB_SIZE, so both apps show identical tiles.
const TILE_W: f32 = 152.0;
const TILE_H: f32 = 172.0;
const TILE_GAP: f32 = 10.0;
/// Approximate horizontal chrome around the file panel (sidebar, page
/// padding, preview panel, gaps, card padding) — the runtime equivalent of
/// the Python app's canvas width when estimating grid columns.
const EXPLORER_CHROME_W: f32 = 596.0;

/// Per-render clone of one table row, so the `uniform_list` closure is
/// 'static and never borrows the root entity during its own render.
#[derive(Clone)]
struct RowSnap {
    index: usize,
    name: String,
    kind: String,
    size: String,
    date: String,
    ready: bool,
    parsed_any: bool,
    checked: bool,
    selected: bool,
    mismatches: Vec<String>,
    /// Grid-mode only: cached thumbnail for this file, if the worker has
    /// produced one (file_browser.py `_tile_img_labels` contents).
    thumb: Option<Arc<RenderImage>>,
}

pub fn page(state: &mut AppState, entity: Entity<App>, window: &mut Window) -> Div {
    let p = palette();
    let mut page = div().flex_1().flex_col().overflow_hidden();
    page = page.child(page_header(
        "File Explorer",
        "Scan a folder, review mismatches, then fix them in one verified batch.",
    ));
    if let Some(banner) = toast(state, entity.clone()) {
        page = page.child(banner);
    }
    page = page.child(toolbar(state, entity.clone()));

    if state.folder.is_none() {
        page = page.child(div().mt_3().child(card(None, vec![
            div().text_color(rgb(p.text_muted)).child(
                "Choose a folder above to scan for photos and videos.",
            ),
        ])));
        return page;
    }

    page = page.child(div().mt_2().flex().flex_row().gap_2().flex_1().overflow_hidden()
        .child(div().flex_1().child(files_table(state, entity.clone(), window)))
        .child(div().w(px(320.0)).child(preview_panel(state))));
    page
}

fn toolbar(state: &mut AppState, entity: Entity<App>) -> Div {
    let p = palette();
    let scan_busy = state.scan.as_ref().is_some_and(|s| s.running);

    let mut choose = button("Choose folder…", p.card, p.text);
    if !scan_busy {
        let e = entity.clone();
        choose.interactivity().element_id = Some("choose-folder".into());
        choose.interactivity().on_click(move |_: &ClickEvent, _window: &mut Window, cx: &mut gpui::App| {
            // The rfd modal blocks with its own message pump; run it off the
            // dispatch borrow via a spawned task + worker thread, then update.
            let e = e.clone();
            cx.spawn(async move |cx| {
                let picked = std::thread::spawn(move || {
                    rfd::FileDialog::new()
                        .set_title("Choose a folder to scan")
                        .pick_folder()
                })
                .join();
                if let Ok(Some(folder)) = picked {
                    e.update(cx, |this, _| {
                        this.state.folder = Some(folder);
                        this.state.selected = None;
                        this.state.selected_meta = None;
                        start_scan(&mut this.state);
                    });
                }
            })
            .detach();
        });
    }

    // Recursive-scan toggle (visual checkbox; click flips the setting).
    let recursive = state.settings.recursive_scan;
    let mut toggle = checkbox_cell(recursive);
    let e = entity.clone();
    toggle.interactivity().element_id = Some("scan-recursive-cb".into());
    toggle.interactivity().on_click(move |_: &ClickEvent, _window: &mut Window, cx: &mut gpui::App| {
        e.update(cx, |this, _| {
            this.state.settings.recursive_scan = !this.state.settings.recursive_scan;
            crate::settings::save_settings(&this.state.settings);
        });
    });
    let mut recursive_label = div().text_sm().text_color(rgb(p.text)).cursor_pointer().child("Include subfolders");
    let e = entity.clone();
    recursive_label.interactivity().element_id = Some("scan-recursive-label".into());
    recursive_label.interactivity().on_click(move |_: &ClickEvent, _window: &mut Window, cx: &mut gpui::App| {
        e.update(cx, |this, _| {
            this.state.settings.recursive_scan = !this.state.settings.recursive_scan;
            crate::settings::save_settings(&this.state.settings);
        });
    });

    let mut row = div().flex().flex_row().items_center().gap_2();
    row = row.child(choose).child(toggle).child(recursive_label);

    if let Some(folder) = &state.folder {
        let e = entity.clone();
        let mut scan_btn = button("Scan folder", p.accent, p.on_accent);
        if !scan_busy {
            scan_btn.interactivity().element_id = Some("scan-folder".into());
            scan_btn.interactivity().on_click(move |_: &ClickEvent, _window: &mut Window, cx: &mut gpui::App| {
                e.update(cx, |this, _| start_scan(&mut this.state));
            });
        }
        row = row.child(scan_btn);

        // View-mode toggle (C3): each label shows the mode it switches TO,
        // same as file_browser.py's _TOGGLE_LABELS. The persisted setting
        // flips immediately; selection is index-based, so it survives the
        // switch untouched.
        let view_label = if state.settings.explorer_view == "grid" { "☰ List" } else { "▦ Grid" };
        let mut view_btn = button(view_label, p.card, p.text);
        view_btn.interactivity().element_id = Some("view-toggle".into());
        let e = entity.clone();
        view_btn.interactivity().on_click(move |_: &ClickEvent, _window: &mut Window, cx: &mut gpui::App| {
            e.update(cx, |this, _| {
                this.state.settings.explorer_view =
                    if this.state.settings.explorer_view == "grid" { "list" } else { "grid" }.to_string();
                crate::settings::save_settings(&this.state.settings);
            });
        });
        row = row.child(view_btn);

        row = row.child(
            div().text_sm().text_color(rgb(p.text_muted)).child(format!("{}", folder.display())),
        );
    }

    let mut children = vec![row];
    if scan_busy {
        let ready = state.metas_ready.iter().filter(|r| **r).count();
        let found = state.scan.as_ref().map(|s| s.found).unwrap_or(0);
        let (text, fraction) = if found > 0 {
            (
                format!("Reading metadata {ready}/{found}…"),
                ready as f32 / found as f32,
            )
        } else {
            ("Walking the folder…".to_string(), 0.0)
        };
        children.push(
            div().flex().flex_col().gap_1()
                .child(
                    div().flex().flex_row().items_center().gap_2()
                        .child(div().text_color(rgb(p.accent)).child(spinner_glyph().to_string()))
                        .child(div().text_sm().child(text)),
                )
                .child(progress_bar(fraction)),
        );
    }
    card(Some("Scan"), children)
}

fn files_table(state: &mut AppState, entity: Entity<App>, window: &mut Window) -> Div {
    let p = palette();
    let scan_busy = state.scan.as_ref().is_some_and(|s| s.running);
    let grid = state.settings.explorer_view == "grid";

    let ready = state.metas_ready.iter().filter(|r| **r).count();
    let reading = !state.files.is_empty() && ready < state.files.len();
    let label = if reading {
        format!(
            "{} files — reading metadata {}/{}",
            state.files.len(),
            ready,
            state.files.len()
        )
    } else {
        format!(
            "{} files — {} need fixing",
            state.files.len(),
            state.mismatches.iter().filter(|m| !m.is_empty()).count()
        )
    };

    let mut fix_btn = button("Fix selected", p.accent, p.on_accent);
    if !scan_busy {
        let e = entity.clone();
        fix_btn.interactivity().element_id = Some("fix-selected".into());
        fix_btn.interactivity().on_click(move |_: &ClickEvent, _window: &mut Window, cx: &mut gpui::App| {
            e.update(cx, |this, cx| {
                let files: Vec<_> = this.state.files.iter().enumerate()
                    .filter(|(i, _)| this.state.checked.get(*i).copied().unwrap_or(false))
                    .map(|(_, f)| f.clone())
                    .collect();
                if files.is_empty() {
                    this.state.toast = Some(("Tick at least one file first.".to_string(), true));
                    this.state.toast_until = std::time::Instant::now() + std::time::Duration::from_secs(4);
                } else {
                    this.state.confirm = Some(crate::state::ConfirmFix {
                        source: this.state.source.clone(),
                        backup: this.state.settings.backup_before_write,
                        files,
                    });
                }
                cx.notify();
            });
        });
    }

    let mut all_cb = checkbox_cell(state.check_all);
    let e = entity.clone();
    all_cb.interactivity().element_id = Some("check-all-cb".into());
    all_cb.interactivity().on_click(move |_: &ClickEvent, _window: &mut Window, cx: &mut gpui::App| {
        e.update(cx, |this, _| {
            let want = !this.state.check_all;
            this.state.check_all = want;
            let mismatches: Vec<usize> = this.state.mismatches.iter().enumerate()
                .filter(|(_, m)| !m.is_empty()).map(|(i, _)| i).collect();
            for (index, checked) in this.state.checked.iter_mut().enumerate() {
                *checked = want || !mismatches.contains(&index);
            }
        });
    });
    let mut all_label = div().text_sm().text_color(rgb(p.text)).cursor_pointer().child("All");
    let e = entity.clone();
    all_label.interactivity().element_id = Some("check-all-label".into());
    all_label.interactivity().on_click(move |_: &ClickEvent, _window: &mut Window, cx: &mut gpui::App| {
        e.update(cx, |this, _| {
            let want = !this.state.check_all;
            this.state.check_all = want;
            let mismatches: Vec<usize> = this.state.mismatches.iter().enumerate()
                .filter(|(_, m)| !m.is_empty()).map(|(i, _)| i).collect();
            for (index, checked) in this.state.checked.iter_mut().enumerate() {
                *checked = want || !mismatches.contains(&index);
            }
        });
    });

    let header = div()
        .flex().flex_row().items_center().justify_between().mb_1()
        .child(div().text_sm().font_weight(gpui::FontWeight::BOLD).child(label))
        .child(div().flex().flex_row().items_center().gap_2().child(all_cb).child(all_label).child(fix_btn));

    // Column header row — same offsets as the virtualized rows below.
    let column_head = div()
        .flex().flex_row().items_center().mb_1()
        .child(div().w(px(18.0)))
        .child(div().w(px(260.0)).text_sm().text_color(rgb(p.text_muted)).child("Name"))
        .child(div().w(px(70.0)).text_sm().text_color(rgb(p.text_muted)).child("Kind"))
        .child(div().w(px(76.0)).text_sm().text_color(rgb(p.text_muted)).child("Size"))
        .child(div().w(px(132.0)).text_sm().text_color(rgb(p.text_muted)).child("File date"))
        .child(div().flex_1().text_sm().text_color(rgb(p.text_muted)).child("Status"));

    // Per-render row snapshots; the uniform_list closure is 'static. In grid
    // mode each render also queues thumbnail requests for the files and
    // attaches any cached thumbnails (mirrors file_browser.py creating
    // tiles and calling _request_thumbnail per visible tile).
    let mut rows: Vec<RowSnap> = Vec::with_capacity(state.files.len());
    for index in 0..state.files.len() {
        let info = state.files[index].clone();
        let parsed_any = state
            .metas
            .get(index)
            .map(|meta| {
                metadata::TIMESTAMP_FIELDS
                    .iter()
                    .any(|field| {
                        meta.get(*field)
                            .map(|text| metadata::parse_exif(text).is_some())
                            .unwrap_or(false)
                    })
            })
            .unwrap_or(false);
        let thumb = if grid {
            crate::state::request_thumbnail(state, &info);
            crate::state::thumb_for(state, &(info.path.clone(), info.file_modify_date))
        } else {
            None
        };
        rows.push(RowSnap {
            index,
            name: info.name.clone(),
            kind: info.kind.clone(),
            size: format_bytes(info.size_bytes),
            date: metadata::fmt(&info.file_modify_date),
            ready: state.metas_ready.get(index).copied().unwrap_or(false),
            parsed_any,
            checked: state.checked.get(index).copied().unwrap_or(false),
            selected: state.selected == Some(index),
            mismatches: state.mismatches.get(index).cloned().unwrap_or_default(),
            thumb,
        });
    }
    let count = rows.len();
    let e = entity.clone();

    // Grid mode (C3): one uniform_list item per tile ROW — a full-width
    // flex row of tiles. Column count uses the Python formula
    // `max(1, (width + GAP) / (W + GAP))` on the estimated file-panel width.
    let list = if grid {
        let avail = (f32::from(window.viewport_size().width) - EXPLORER_CHROME_W).max(TILE_W);
        let cols = (((avail + TILE_GAP) / (TILE_W + TILE_GAP)) as usize).max(1);
        let row_count = count.div_ceil(cols);
        uniform_list("files-grid", row_count, move |range, _window: &mut Window, _cx: &mut gpui::App| {
            range.map(|row_index| {
                let mut row = div()
                    .flex().flex_row().gap(px(TILE_GAP))
                    .h(px(TILE_H + TILE_GAP));
                for col in 0..cols {
                    let index = row_index * cols + col;
                    if index >= count {
                        break;
                    }
                    row = row.child(grid_tile(rows[index].clone(), e.clone()));
                }
                row
            }).collect::<Vec<Div>>()
        })
        .h(px(TABLE_H))
    } else {
        uniform_list("files", count, move |range, _window: &mut Window, _cx: &mut gpui::App| {
            range.map(|index| {
                let snap = rows[index].clone();
                let row_e = e.clone();
                let mut row = div()
                    .flex().flex_row().items_center().h(px(ROW_H))
                    .when(snap.selected, |this| this.bg(rgb(p.warn_bg)).rounded_sm())
                    .cursor_pointer();
                row.interactivity().element_id = Some(format!("file-row-{}", snap.index).into());
                row.interactivity().on_click(move |_: &ClickEvent, _window: &mut Window, cx: &mut gpui::App| {
                    row_e.update(cx, |this, _| {
                        this.state.selected = Some(snap.index);
                        this.state.selected_meta = this.state.metas.get(snap.index).cloned();
                    });
                });

                let mut check = checkbox_cell(snap.checked);
                let e2 = e.clone();
                check.interactivity().element_id = Some(format!("file-check-{}", snap.index).into());
                check.interactivity().on_click(move |_: &ClickEvent, _window: &mut Window, cx: &mut gpui::App| {
                    e2.update(cx, |this, _| {
                        if let Some(c) = this.state.checked.get_mut(snap.index) {
                            *c = !*c;
                        }
                    });
                });

                let status = if !snap.ready {
                    div().flex().flex_row().items_center().gap_1()
                        .child(div().text_color(rgb(p.accent)).child(spinner_glyph().to_string()))
                        .child(div().text_sm().text_color(rgb(p.text_muted)).child("reading…"))
                } else if !snap.mismatches.is_empty() {
                    div().text_sm().font_weight(gpui::FontWeight::BOLD).text_color(rgb(p.yellow))
                        .truncate()
                        .child(snap.mismatches.join(", "))
                } else if snap.parsed_any {
                    div().text_sm().font_weight(gpui::FontWeight::BOLD).text_color(rgb(p.green)).child("OK")
                } else {
                    div().text_sm().text_color(rgb(p.text_muted)).child("no embedded dates")
                };

                row
                    .child(div().w(px(22.0)).child(check))
                    .child(div().w(px(260.0)).text_sm().truncate().child(snap.name))
                    .child(div().w(px(70.0)).text_sm().truncate().child(snap.kind))
                    .child(div().w(px(76.0)).text_sm().child(snap.size))
                    .child(div().w(px(132.0)).text_sm().child(snap.date))
                    .child(div().flex_1().child(status))
            }).collect::<Vec<Div>>()
        })
        // The list needs an explicit height: with the default Auto sizing
        // behavior it lays out at 0x0 inside a sized wrapper and renders no
        // rows at all.
        .h(px(TABLE_H))
    };

    let mut table = div()
        .bg(rgb(p.card))
        .border_1()
        .border_color(rgb(p.border))
        .rounded_md()
        .px_3()
        .py_2()
        .child(header);
    if !grid {
        table = table.child(column_head);
    }
    table = table.child(list);

    // Source selector + re-evaluate.
    let mut modify_btn = source_pill("FileModifyDate", state.source == processor::FILE_MODIFY_SOURCE);
    let e = entity.clone();
    modify_btn.interactivity().element_id = Some("source-modify".into());
    modify_btn.interactivity().on_click(move |_: &ClickEvent, _window: &mut Window, cx: &mut gpui::App| {
        e.update(cx, |this, _| {
            this.state.source = processor::FILE_MODIFY_SOURCE.to_string();
            recompute(&mut this.state);
        });
    });
    let mut create_btn = source_pill("FileCreateDate", state.source == processor::FILE_CREATE_SOURCE);
    let e = entity.clone();
    create_btn.interactivity().element_id = Some("source-create".into());
    create_btn.interactivity().on_click(move |_: &ClickEvent, _window: &mut Window, cx: &mut gpui::App| {
        e.update(cx, |this, _| {
            this.state.source = processor::FILE_CREATE_SOURCE.to_string();
            recompute(&mut this.state);
        });
    });
    let mut reeval = button("Re-evaluate mismatches", p.card, p.text);
    let e = entity.clone();
    reeval.interactivity().element_id = Some("re-evaluate".into());
    reeval.interactivity().on_click(move |_: &ClickEvent, _window: &mut Window, cx: &mut gpui::App| {
        e.update(cx, |this, _| recompute(&mut this.state));
    });
    table = table.child(
        div().mt_2().flex().flex_row().items_center().gap_2()
            .child(div().text_sm().text_color(rgb(p.text_muted)).child("Compare against:"))
            .child(modify_btn)
            .child(create_btn)
            .child(reeval),
    );
    table
}

/// One grid tile — the Rust twin of file_browser.py `_create_tile`: a
/// thumbnail area (cached thumbnail or the kind-icon fallback), a truncated
/// name, and a "size · date" meta line. Clicking selects the file, same as
/// the list rows; the selection highlight matches the Rust list style.
fn grid_tile(snap: RowSnap, e: Entity<App>) -> Div {
    let p = palette();
    let index = snap.index;
    let mut tile = div()
        .w(px(TILE_W))
        .h(px(TILE_H))
        .rounded_lg()
        .cursor_pointer()
        .flex()
        .flex_col()
        .items_center()
        .when(snap.selected, |this| this.bg(rgb(p.warn_bg)));
    tile.interactivity().element_id = Some(format!("grid-tile-{}", index).into());
    tile.interactivity().on_click(move |_: &ClickEvent, _window: &mut Window, cx: &mut gpui::App| {
        e.update(cx, |this, _| {
            this.state.selected = Some(index);
            this.state.selected_meta = this.state.metas.get(index).cloned();
        });
    });

    // Thumbnail area: cached thumbnail when the worker produced one,
    // otherwise the kind-icon fallback (videos, HEIC, undecodable files) —
    // file_browser.py's thumb_label logic.
    let mut area = div()
        .w(px(128.0))
        .h(px(84.0))
        .mt_3()
        .rounded_sm()
        .overflow_hidden()
        .flex()
        .items_center()
        .justify_center();
    match snap.thumb {
        Some(image) => {
            area = area.child(img(image).w_full().h_full().object_fit(ObjectFit::Contain));
        }
        None => {
            area = area.child(
                div().text_2xl().text_color(rgb(p.text_muted)).child(config::media_icon(&snap.kind)),
            );
        }
    }

    // Tile meta line: "size · YYYY-MM-DD" (file_browser.py `_format_date_short`).
    let short_date: String = snap.date.chars().take(10).collect();

    tile
        .child(area)
        .child(div().text_sm().max_w(px(140.0)).truncate().child(truncate_name(&snap.name, 18)))
        .child(div().text_sm().text_color(rgb(p.text_muted)).child(format!("{} · {}", snap.size, short_date)))
}

/// file_browser.py `_truncate`: shorten a file name for the tile caption,
/// keeping the extension.
fn truncate_name(name: &str, limit: usize) -> String {
    if name.chars().count() <= limit {
        return name.to_string();
    }
    if let Some(dot_pos) = name.rfind('.') {
        let (stem, dot) = name.split_at(dot_pos);
        let keep = limit.saturating_sub(dot.chars().count() + 2).max(4).min(stem.chars().count());
        let trimmed: String = stem.chars().take(keep).collect::<String>();
        return format!("{}…{}", trimmed.trim_end(), dot);
    }
    let trimmed: String = name.chars().take(limit.saturating_sub(1)).collect::<String>();
    format!("{}…", trimmed.trim_end())
}

fn preview_panel(state: &AppState) -> Div {
    let p = palette();
    let Some(index) = state.selected else {
        return div()
            .bg(rgb(p.card))
            .border_1()
            .border_color(rgb(p.border))
            .rounded_md()
            .p_3()
            .text_color(rgb(p.text_muted))
            .child("Select a file to preview its metadata.");
    };
    let Some(info) = state.files.get(index) else {
        return div();
    };
    let embedded = state.selected_meta.clone().unwrap_or_default();

    let mut panel = div()
        .bg(rgb(p.card))
        .border_1()
        .border_color(rgb(p.border))
        .rounded_md()
        .p_3()
        .flex().flex_col().gap_1()
        .child(div().font_weight(gpui::FontWeight::BOLD).text_color(rgb(p.accent)).child(info.name.clone()))
        .child(div().border_b_1().border_color(rgb(p.border)));

    for field in metadata::TIMESTAMP_FIELDS.iter() {
        let source_dt = if state.source == processor::FILE_CREATE_SOURCE {
            &info.file_create_date
        } else {
            &info.file_modify_date
        };
        let embedded_value = embedded.get(*field).cloned();
        let color = match &embedded_value {
            None => p.red,
            Some(text) => match metadata::parse_exif(text) {
                Some(dt) if metadata::dates_equal(&dt, source_dt) => p.green,
                Some(_) => p.yellow,
                // Unparseable: a placeholder, never a false mismatch.
                None => p.text_muted,
            },
        };
        let display = embedded_value.unwrap_or_else(|| "—".to_string());
        panel = panel.child(
            div().flex().flex_row().gap_2()
                .child(div().text_sm().font_weight(gpui::FontWeight::BOLD).text_color(rgb(p.text_muted))
                    .child(format!("{field}:")))
                .child(div().text_sm().text_color(rgb(color)).child(display)),
        );
    }

    panel = panel
        .child(div().mt_1().border_t_1().border_color(rgb(p.border)))
        .child(div().text_sm().font_weight(gpui::FontWeight::BOLD).text_color(rgb(p.text_muted)).child("File system"))
        .child(div().text_sm().child(format!("Modified: {}", metadata::fmt(&info.file_modify_date))))
        .child(div().text_sm().child(format!("Created:  {}", metadata::fmt(&info.file_create_date))));
    panel
}

/// Kick off a background scan; results arrive through `poll_scan`.
pub fn start_scan(state: &mut AppState) {
    let Some(folder) = state.folder.clone() else { return };
    if state.scan.as_ref().is_some_and(|s| s.running) {
        return;
    }
    let recursive = state.settings.recursive_scan;
    let engine = state.engine.clone();
    let (tx, rx) = std::sync::mpsc::channel();
    std::thread::spawn(move || {
        scanner::scan_pipeline(&folder, recursive, engine.as_ref(), tx);
    });
    state.scan = Some(crate::state::ScanUi { rx, running: true, found: 0 });
}

/// Recompute the mismatch list for one row (used as metadata streams in).
/// Only fields whose embedded value parses AND disagrees count as mismatches;
/// missing or unparseable fields are placeholders (core/metadata.py semantics:
/// matches=None, never a false mismatch).
pub fn recompute_row(state: &mut AppState, index: usize) {
    let Some((info, embedded)) = state.files.get(index).zip(state.metas.get(index)) else {
        return;
    };
    let source_dt = if state.source == processor::FILE_CREATE_SOURCE {
        &info.file_create_date
    } else {
        &info.file_modify_date
    };
    let blocked = engine::unwritable_tags(&info.extension);
    let mut out = Vec::new();
    for field in metadata::TIMESTAMP_FIELDS.iter() {
        if blocked.contains(field) {
            continue;
        }
        if let Some(text) = embedded.get(*field) {
            if let Some(dt) = metadata::parse_exif(text) {
                if !metadata::dates_equal(&dt, source_dt) {
                    out.push(field.to_string());
                }
            }
        }
    }
    if index < state.mismatches.len() {
        state.mismatches[index] = out;
    }
}

pub fn recompute(state: &mut AppState) {
    for index in 0..state.files.len() {
        recompute_row(state, index);
    }
}

fn format_bytes(bytes: u64) -> String {
    const UNITS: [&str; 4] = ["B", "KB", "MB", "GB"];
    let mut value = bytes as f64;
    let mut unit = 0;
    while value >= 1024.0 && unit < UNITS.len() - 1 {
        value /= 1024.0;
        unit += 1;
    }
    if unit == 0 {
        format!("{bytes} {}", UNITS[0])
    } else {
        format!("{value:.1} {}", UNITS[unit])
    }
}

// --- small widgets -------------------------------------------------------------

pub(crate) fn button(label: &str, bg: u32, fg: u32) -> Div {
    div()
        .px_3()
        .py_1()
        .rounded_sm()
        .cursor_pointer()
        .bg(rgb(bg))
        .text_color(rgb(fg))
        .child(label.to_owned())
}

pub(crate) fn checkbox_cell(checked: bool) -> Div {
    let p = palette();
    let mut cell = div()
        .w(px(14.0))
        .h(px(14.0))
        .rounded_sm()
        .border_1()
        .border_color(rgb(p.border))
        .cursor_pointer()
        .items_center()
        .justify_center();
    if checked {
        cell = cell.bg(rgb(p.accent)).border_color(rgb(p.accent));
    }
    cell
}

pub(crate) fn source_pill(label: &str, active: bool) -> Div {
    let p = palette();
    div()
        .px_2()
        .py_1()
        .rounded_sm()
        .cursor_pointer()
        .text_sm()
        .bg(rgb(if active { p.accent } else { p.card }))
        .text_color(rgb(if active { p.on_accent } else { p.text }))
        .border_1()
        .border_color(rgb(p.border))
        .child(label.to_owned())
}

// --- modals (absolute overlays inside the root render) -------------------------

/// Fix-confirmation modal.
pub fn confirm_modal(state: &mut AppState, entity: Entity<App>) -> Div {
    let p = palette();
    let Some(confirm) = state.confirm.clone() else { return div() };

    let mut names: Vec<Div> = confirm.files.iter().take(8).map(|file| {
        div().text_sm().child(format!("• {}", file.name))
    }).collect();
    if confirm.files.len() > 8 {
        names.push(
            div().text_sm().text_color(rgb(p.text_muted))
                .child(format!("… and {} more", confirm.files.len() - 8)),
        );
    }

    let mut backup_row = div().flex().flex_row().items_center().gap_2();
    let mut backup_cb = checkbox_cell(confirm.backup);
    let e = entity.clone();
    backup_cb.interactivity().element_id = Some("confirm-backup-cb".into());
    backup_cb.interactivity().on_click(move |_: &ClickEvent, _window: &mut Window, cx: &mut gpui::App| {
        e.update(cx, |this, _| {
            if let Some(c) = this.state.confirm.as_mut() {
                c.backup = !c.backup;
            }
        });
    });
    backup_row = backup_row
        .child(backup_cb)
        .child(div().text_sm().child("Create .bak backups before writing"));

    // Source picker: filesystem timestamps or any embedded field — the same
    // options the desktop app's Monitor page offers. Files whose embedded
    // source is missing are skipped by the batch with an honest message.
    let mut source_row = div()
        .flex().flex_row().items_center().gap_1().flex_wrap();
    source_row = source_row.child(
        div().text_sm().text_color(rgb(p.text_muted)).child("Copy from:"),
    );
    let source_options: Vec<String> = [
        processor::FILE_MODIFY_SOURCE.to_string(),
        processor::FILE_CREATE_SOURCE.to_string(),
    ]
    .into_iter()
    .chain(metadata::TIMESTAMP_FIELDS.iter().map(|f| f.to_string()))
    .collect();
    for option in source_options.iter() {
        let active = confirm.source == *option;
        let label = option.replace(" (filesystem)", "");
        let mut pill = source_pill(&label, active);
        let e = entity.clone();
        let option = option.clone();
        pill.interactivity().element_id = Some(format!("confirm-source-{}", option).into());
        pill.interactivity().on_click(move |_: &ClickEvent, _window: &mut Window, cx: &mut gpui::App| {
            e.update(cx, |this, _| {
                if let Some(c) = this.state.confirm.as_mut() {
                    c.source = option.clone();
                }
            });
        });
        source_row = source_row.child(pill);
    }

    let mut run = button("Run fix", p.accent, p.on_accent);
    let e = entity.clone();
    run.interactivity().element_id = Some("confirm-run".into());
    run.interactivity().on_click(move |_: &ClickEvent, _window: &mut Window, cx: &mut gpui::App| {
        e.update(cx, |this, _| {
            let confirm = this.state.confirm.take().unwrap();
            crate::state::start_batch(&mut this.state, confirm.files, confirm.source, confirm.backup);
        });
    });
    let mut cancel = button("Cancel", p.card, p.text);
    let e = entity.clone();
    cancel.interactivity().element_id = Some("confirm-cancel".into());
    cancel.interactivity().on_click(move |_: &ClickEvent, _window: &mut Window, cx: &mut gpui::App| {
        e.update(cx, |this, _| this.state.confirm = None);
    });

    div()
        .absolute()
        .inset_0()
        .flex()
        .items_center()
        .justify_center()
        .bg(rgba(0x000000a0))
        .child(
            div()
                .w(px(560.0))
                .bg(rgb(p.card))
                .border_1()
                .border_color(rgb(p.border))
                .rounded_md()
                .p_4()
                .flex().flex_col().gap_2()
                .child(div().font_weight(gpui::FontWeight::BOLD)
                    .child(format!("{} file(s) will be updated.", confirm.files.len())))
                .children(names)
                .child(source_row)
                .child(div().text_sm().text_color(rgb(p.text_muted))
                    .child(format!("Destinations: {}", metadata::TIMESTAMP_FIELDS.join(", "))))
                .child(backup_row)
                .child(div().mt_2().flex().flex_row().gap_2().child(run).child(cancel)),
        )
}

/// Post-batch ".bak cleanup" question (kept by default, same as desktop).
/// The prompt text is supplied by whoever raised the question (batch finish
/// or restore-backup completion).
pub fn bak_modal(state: &mut AppState, entity: Entity<App>) -> Div {
    let p = palette();
    let Some((prompt, paths)) = state.bak_delete.clone() else { return div() };

    let mut yes = button("Yes, delete them", p.card, p.text);
    let e = entity.clone();
    yes.interactivity().element_id = Some("bak-yes".into());
    yes.interactivity().on_click(move |_: &ClickEvent, _window: &mut Window, cx: &mut gpui::App| {
        e.update(cx, |this, _| {
            let (_, paths) = this.state.bak_delete.take().unwrap();
            let mut removed = 0;
            for path in &paths {
                if std::fs::remove_file(path).is_ok() {
                    removed += 1;
                }
            }
            this.state.toast = Some((format!("Deleted {removed} backup file(s)."), false));
            this.state.toast_until = std::time::Instant::now() + std::time::Duration::from_secs(4);
        });
    });

    let mut no = button("No, keep them (default)", p.accent, p.on_accent);
    let e = entity.clone();
    no.interactivity().element_id = Some("bak-no".into());
    no.interactivity().on_click(move |_: &ClickEvent, _window: &mut Window, cx: &mut gpui::App| {
        e.update(cx, |this, _| {
            let (_, paths) = this.state.bak_delete.take().unwrap();
            this.state.toast = Some((format!("Kept {} backup file(s).", paths.len()), false));
            this.state.toast_until = std::time::Instant::now() + std::time::Duration::from_secs(4);
        });
    });

    div()
        .absolute()
        .inset_0()
        .flex()
        .items_center()
        .justify_center()
        .bg(rgba(0x000000a0))
        .child(
            div()
                .w(px(440.0))
                .bg(rgb(p.card))
                .border_1()
                .border_color(rgb(p.border))
                .rounded_md()
                .p_4()
                .flex().flex_col().gap_3()
                .child(div().font_weight(gpui::FontWeight::BOLD).child(prompt))
                .child(div().flex().flex_row().gap_2().child(yes).child(no)),
        )
}
