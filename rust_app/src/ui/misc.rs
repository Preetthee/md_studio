//! Dashboard, Monitor, History and Settings pages.

use gpui::{div, px, rgb, rgba, prelude::*, ClickEvent, Div, Entity, Window};

use crate::config::{data_dir, palette, APP_NAME};
use crate::engine::{create_engine, engine_label, ENGINE_NAMES, EXIFTOOL};
use crate::processor;
use crate::processor::{clear_history, export_report, JobRecord};
use crate::settings::save_settings;
use crate::state::AppState;
use crate::ui::{card, page_header, progress_bar, stat, toast};
use crate::ui::App;

use super::explorer::{button, checkbox_cell, source_pill};

// --- Dashboard ---------------------------------------------------------------

pub fn dashboard(state: &mut AppState, _entity: Entity<App>) -> Div {
    let p = palette();
    let mut page = div().flex_1().flex_col().overflow_hidden();
    page = page.child(page_header(
        "Dashboard",
        "Overview of the library, engines and recent activity.",
    ));
    if let Some(banner) = toast(state, _entity.clone()) {
        page = page.child(banner);
    }

    // Quick actions — same shortcuts as the desktop app's dashboard.
    let mut open_explorer = button("Open File Explorer", p.accent, p.on_accent);
    let e = _entity.clone();
    open_explorer.interactivity().element_id = Some("dash-open-explorer".into());
    open_explorer.interactivity().on_click(move |_: &ClickEvent, _window: &mut Window, cx: &mut gpui::App| {
        e.update(cx, |this, _| this.state.nav = "explorer");
    });
    let mut open_monitor = button("Open Monitor", p.card, p.text);
    let e = _entity.clone();
    open_monitor.interactivity().element_id = Some("dash-open-monitor".into());
    open_monitor.interactivity().on_click(move |_: &ClickEvent, _window: &mut Window, cx: &mut gpui::App| {
        e.update(cx, |this, _| this.state.nav = "monitor");
    });
    page = page
        .child(div().mb_3().flex().flex_row().gap_2().child(open_explorer).child(open_monitor));

    let total = state.files.len();
    let mismatched = state.mismatches.iter().filter(|m| !m.is_empty()).count();
    page = page.child(
        div().flex().flex_row().gap_3()
            .child(stat("Media files scanned", &total.to_string(), p.text))
            .child(stat(
                "Files needing fixes",
                &mismatched.to_string(),
                if mismatched == 0 { p.green } else { p.yellow },
            )),
    );

    let available = state.engine.is_available();
    page = page.child(div().mt_3().flex().flex_row().gap_3().child(
        card(Some("Active engine"), vec![
            div().font_weight(gpui::FontWeight::BOLD).text_color(rgb(p.accent)).child(state.engine.label()),
            div().text_sm().text_color(rgb(p.text_muted)).child(format!(
                "Version: {}",
                state.engine_version.clone().unwrap_or_else(|| "unknown".into())
            )),
            div().text_sm().text_color(rgb(if available { p.green } else { p.red })).child(
                if available { "Available" } else { "Not found — install ExifTool or switch engine" },
            ),
        ]),
    ).child(
        card(Some("Data directory"), vec![
            div().text_sm().child(format!("{}", data_dir().display())),
            div().text_sm().text_color(rgb(p.text_muted)).child(
                "Settings, history and backups live next to the app when writable, otherwise in %LOCALAPPDATA%.",
            ),
        ]),
    ));

    let recent: Vec<Div> = if state.history.is_empty() {
        vec![div().text_sm().text_color(rgb(p.text_muted)).child("No batch jobs recorded yet.")]
    } else {
        state.history.iter().take(3).map(|job| {
            div().text_sm().child(format!(
                "{} — {} → {} | completed {} / skipped {} / failed {}{}",
                job.finished,
                job.source,
                job.destinations.join(", "),
                job.completed,
                job.skipped,
                job.failed,
                if job.cancelled { "  [cancelled]" } else { "" },
            ))
        }).collect()
    };
    page = page.child(div().mt_3().child(card(Some("Recent activity"), recent)));
    page
}

// --- Monitor ------------------------------------------------------------------

pub fn monitor(state: &mut AppState, _entity: Entity<App>) -> Div {
    let p = palette();
    let mut page = div().flex_1().flex_col().overflow_hidden();
    page = page.child(page_header("Monitor", "Live progress of the running batch (if any)."));
    if let Some(banner) = toast(state, _entity.clone()) {
        page = page.child(banner);
    }

    match state.batch.as_ref() {
        None => page = page.child(card(None, vec![
            div().text_sm().text_color(rgb(p.text_muted)).child("No batch has run yet."),
        ])),
        Some(batch) => {
            if batch.running {
                let total = batch.total;
                let index = batch.index;
                let fraction = if total == 0 { 0.0 } else { index as f32 / total as f32 };

                let mut toggle = button(if batch.paused { "Resume" } else { "Pause" }, p.card, p.text);
                let e = _entity.clone();
                toggle.interactivity().element_id = Some("monitor-toggle".into());
                toggle.interactivity().on_click(move |_: &ClickEvent, _window: &mut Window, cx: &mut gpui::App| {
                    e.update(cx, |this, _| {
                        if let Some(b) = this.state.batch.as_mut() {
                            let new = !b.paused;
                            b.pause.store(new, std::sync::atomic::Ordering::Relaxed);
                            b.paused = new;
                        }
                    });
                });
                let mut cancel = button("Cancel batch", p.card, p.red);
                let e = _entity.clone();
                cancel.interactivity().element_id = Some("monitor-cancel".into());
                cancel.interactivity().on_click(move |_: &ClickEvent, _window: &mut Window, cx: &mut gpui::App| {
                    e.update(cx, |this, _| {
                        if let Some(b) = this.state.batch.as_ref() {
                            b.cancel.store(true, std::sync::atomic::Ordering::Relaxed);
                        }
                    });
                });

                page = page.child(card(
                    Some(if batch.paused { "Paused" } else { "Running" }),
                    vec![
                        div().font_weight(gpui::FontWeight::BOLD).child(format!(
                            "File {}/{} — {}",
                            index + 1,
                            total,
                            batch.current_name
                        )),
                        progress_bar(fraction),
                        div().text_sm().text_color(rgb(p.text_muted))
                            .child(format!("{:.0}%", fraction * 100.0)),
                        div().flex().flex_row().gap_2().child(toggle).child(cancel),
                    ],
                ));
            } else if let Some(summary) = batch.finished.clone() {
                let mut children = vec![
                    div().font_weight(gpui::FontWeight::BOLD).child(format!(
                        "Completed {} · Skipped {} · Failed {} · {}s{}",
                        summary.completed,
                        summary.skipped,
                        summary.failed,
                        summary.elapsed_secs,
                        if summary.cancelled { " (cancelled)" } else { "" },
                    )),
                ];
                for name in summary.files.iter().take(20) {
                    children.push(div().text_sm().child(format!("• {name}")));
                }
                if summary.files.len() > 20 {
                    children.push(div().text_sm().child(format!("… and {} more", summary.files.len() - 20)));
                }
                page = page.child(card(Some("Last batch finished"), children));
            }
        }
    }

    // Restore-backup card (user-requested): copy every .bak sibling back
    // over its original in the loaded folder(s), confirm first, then offer
    // the .bak cleanup once (kept by default) — same flow as the desktop.
    let mut restore = button("Restore backups", p.card, p.text);
    let e = _entity.clone();
    restore.interactivity().element_id = Some("restore-backups".into());
    restore.interactivity().on_click(move |_: &ClickEvent, _window: &mut Window, cx: &mut gpui::App| {
        e.update(cx, |this, _| {
            if this.state.files.is_empty() {
                this.state.toast = Some((
                    "Restore needs a loaded folder — open one in File Explorer first.".to_string(),
                    true,
                ));
                this.state.toast_until = std::time::Instant::now() + std::time::Duration::from_secs(5);
                return;
            }
            let mut dirs: Vec<std::path::PathBuf> = Vec::new();
            for file in &this.state.files {
                if let Some(parent) = file.path.parent() {
                    let parent = parent.to_path_buf();
                    if !dirs.contains(&parent) {
                        dirs.push(parent);
                    }
                }
            }
            let pairs = processor::find_backups(&dirs);
            if pairs.is_empty() {
                this.state.toast = Some((
                    "No .bak backups found for the loaded folder's media files.".to_string(),
                    false,
                ));
                this.state.toast_until = std::time::Instant::now() + std::time::Duration::from_secs(5);
                return;
            }
            let missing = pairs.iter().filter(|(original, _)| !original.exists()).count();
            this.state.restore = Some(crate::state::RestoreConfirm { pairs, missing });
        });
    });
    page = page.child(div().mt_3().child(card(
        Some("Undo a batch"),
        vec![
            div().text_sm().text_color(rgb(p.text_muted)).child(
                "Copies every .bak backup back over its original in the loaded folder. Backups are kept unless you choose to delete them afterwards.",
            ),
            div().child(restore),
        ],
    )));
    page
}

/// Restore-backup confirmation modal. The copy itself runs on a worker
/// thread (whole files can be large); the result lands as a toast plus the
/// one-time ".bak delete?" question.
pub fn restore_modal(state: &mut AppState, entity: Entity<App>) -> Div {
    let p = palette();
    let Some(confirm) = state.restore.clone() else { return div() };

    let mut run = button("Restore backups", p.accent, p.on_accent);
    let e = entity.clone();
    run.interactivity().element_id = Some("restore-run".into());
    run.interactivity().on_click(move |_: &ClickEvent, _window: &mut Window, cx: &mut gpui::App| {
        let e2 = e.clone();
        cx.spawn(async move |cx| {
            let pairs: Vec<(std::path::PathBuf, std::path::PathBuf)> = {
                let mut taken = Vec::new();
                e2.update(cx, |this, _| {
                    if let Some(c) = this.state.restore.take() {
                        taken = c.pairs;
                    }
                });
                taken
            };
            if pairs.is_empty() {
                return;
            }
            let pairs_clone = pairs.len();
            let backup_paths: Vec<std::path::PathBuf> =
                pairs.iter().map(|(_, backup)| backup.clone()).collect();
            let result = std::thread::spawn(move || processor::restore_backups(&pairs))
                .join()
                .unwrap_or_else(|_| processor::RestoreResult {
                    restored: 0,
                    recreated: 0,
                    failed: pairs_clone,
                    errors: vec!["Restore worker failed.".to_string()],
                });
            e2.update(cx, |this, _| {
                let mut message = format!(
                    "Restored {} file(s), recreated {} missing, failed {}.",
                    result.restored, result.recreated, result.failed
                );
                if let Some(first) = result.errors.first() {
                    message = format!("{message} First error: {first}");
                }
                this.state.toast = Some((message, result.failed > 0));
                this.state.toast_until = std::time::Instant::now() + std::time::Duration::from_secs(6);
                if result.restored + result.recreated > 0 {
                    this.state.bak_delete = Some((
                        format!("Delete the {} .bak file(s) now?", backup_paths.len()),
                        backup_paths,
                    ));
                }
            });
        })
        .detach();
    });

    let mut cancel = button("Cancel", p.card, p.text);
    let e = entity.clone();
    cancel.interactivity().element_id = Some("restore-cancel".into());
    cancel.interactivity().on_click(move |_: &ClickEvent, _window: &mut Window, cx: &mut gpui::App| {
        e.update(cx, |this, _| this.state.restore = None);
    });

    let mut detail = div().text_sm().text_color(rgb(p.text_muted)).child(format!(
        "Restore {} backup file(s) over their originals?",
        confirm.pairs.len()
    ));
    if confirm.missing > 0 {
        detail = detail.child(div().child(format!(
            "{} original(s) are missing and will be recreated.",
            confirm.missing
        )));
    }

    div()
        .absolute()
        .inset_0()
        .flex()
        .items_center()
        .justify_center()
        .bg(rgba(0x000000a0))
        .child(
            div()
                .w(px(460.0))
                .bg(rgb(p.card))
                .border_1()
                .border_color(rgb(p.border))
                .rounded_md()
                .p_4()
                .flex().flex_col().gap_3()
                .child(div().font_weight(gpui::FontWeight::BOLD).child("Restore backups"))
                .child(detail)
                .child(div().flex().flex_row().gap_2().child(run).child(cancel)),
        )
}

// --- History -------------------------------------------------------------------

pub fn history(state: &mut AppState, entity: Entity<App>) -> Div {
    let p = palette();
    let mut page = div().flex_1().flex_col().overflow_hidden();
    page = page.child(page_header("History", "The last 100 batch jobs, stored in the data directory."));
    if let Some(banner) = toast(state, entity.clone()) {
        page = page.child(banner);
    }

    let jobs = state.history.clone();
    let mut export = button("Export report", p.card, p.text);
    let e = entity.clone();
    export.interactivity().element_id = Some("history-export".into());
    export.interactivity().on_click(move |_: &ClickEvent, _window: &mut Window, cx: &mut gpui::App| {
        e.update(cx, |this, _| {
            match export_report(&this.state.history) {
                Ok(path) => {
                    this.state.toast = Some((format!("Report written to {}", path.display()), false));
                    this.state.toast_until = std::time::Instant::now() + std::time::Duration::from_secs(5);
                }
                Err(err) => {
                    this.state.toast = Some((format!("Export failed: {err}"), true));
                    this.state.toast_until = std::time::Instant::now() + std::time::Duration::from_secs(5);
                }
            }
        });
    });
    let mut clear = button("Clear history", p.card, p.text);
    let e = entity.clone();
    clear.interactivity().element_id = Some("history-clear".into());
    clear.interactivity().on_click(move |_: &ClickEvent, _window: &mut Window, cx: &mut gpui::App| {
        e.update(cx, |this, _| {
            clear_history();
            this.state.history = Vec::new();
            this.state.toast = Some(("History cleared.".to_string(), false));
            this.state.toast_until = std::time::Instant::now() + std::time::Duration::from_secs(3);
        });
    });
    page = page.child(div().flex().flex_row().gap_2().child(export).child(clear));

    if jobs.is_empty() {
        page = page.child(div().mt_2().child(card(None, vec![
            div().text_sm().text_color(rgb(p.text_muted)).child("No jobs recorded yet."),
        ])));
        return page;
    }

    let mut list = div().mt_2().flex().flex_col().gap_2();
    list.interactivity().base_style.overflow.y = Some(gpui::Overflow::Scroll);
    for job in jobs.iter() {
        list = list.child(history_card(job));
    }
    page = page.child(list);
    page
}

fn history_card(job: &JobRecord) -> Div {
    let p = palette();
    let mut row = div().flex().flex_row().items_center().gap_2();
    row = row.child(
        div().text_sm().child(format!("{} → {}", job.source, job.destinations.join(", "))),
    );
    if job.cancelled {
        row = row.child(div().text_sm().text_color(rgb(p.yellow)).child("cancelled"));
    }
    card(Some(&job.finished), vec![
        row,
        div().text_sm().text_color(rgb(p.text_muted)).child(format!(
            "completed {} · skipped {} · failed {} · {}s",
            job.completed, job.skipped, job.failed, job.elapsed_secs
        )),
    ])
}

// --- Settings -------------------------------------------------------------------

pub fn settings(state: &mut AppState, entity: Entity<App>) -> Div {
    let p = palette();
    let mut page = div().flex_1().flex_col().overflow_hidden();
    page = page.child(page_header("Settings", "Engine choice, backups and scanning defaults."));
    if let Some(banner) = toast(state, entity.clone()) {
        page = page.child(banner);
    }

    // Appearance picker — the same dark/light themes as the desktop app.
    let mut appearance_row = div().flex().flex_row().items_center().gap_2();
    for (key, label) in [("dark", "Dark"), ("light", "Light")] {
        let active = state.settings.appearance == key;
        let mut pill = source_pill(label, active);
        let e = entity.clone();
        let key = key.to_string();
        pill.interactivity().element_id = Some(format!("appearance-{key}").into());
        pill.interactivity().on_click(move |_: &ClickEvent, _window: &mut Window, cx: &mut gpui::App| {
            e.update(cx, |this, _| {
                this.state.settings.appearance = key.clone();
                save_settings(&this.state.settings);
                crate::config::set_theme(&key);
                this.state.toast = Some((format!("Theme set to {key}."), false));
                this.state.toast_until = std::time::Instant::now() + std::time::Duration::from_secs(3);
            });
        });
        appearance_row = appearance_row.child(pill);
    }
    page = page.child(div().child(card(
        Some("Appearance"),
        vec![
            div().text_sm().text_color(rgb(p.text_muted))
                .child("Charcoal & Amber dark theme or the warm light theme."),
            appearance_row,
        ],
    )));

    // Engine choice list.
    let mut engine_rows = div().flex().flex_col().gap_1();
    for name in ENGINE_NAMES.iter() {
        let active = state.engine_choice == *name;
        let mut row = div()
            .flex().flex_row().items_center().gap_2()
            .cursor_pointer()
            .child(checkbox_cell(active))
            .child(div().text_sm().child(engine_label(name)));
        let e = entity.clone();
        let name = name.to_string();
        row.interactivity().element_id = Some(format!("engine-{name}").into());
        row.interactivity().on_click(move |_: &ClickEvent, _window: &mut Window, cx: &mut gpui::App| {
            e.update(cx, |this, _| this.state.engine_choice = name.clone());
        });
        engine_rows = engine_rows.child(row);
    }

    let mut engine_children = vec![engine_rows];
    if state.engine_choice == EXIFTOOL {
        let probe = create_engine(EXIFTOOL);
        if probe.is_available() {
            engine_children.push(
                div().text_sm().text_color(rgb(p.green)).child(format!(
                    "ExifTool {} found.",
                    probe.version().unwrap_or_else(|| "unknown".into())
                )),
            );
        } else {
            engine_children.push(
                div().text_sm().text_color(rgb(p.yellow))
                    .child("ExifTool was not found on PATH or in data\\tools."),
            );
        }
    } else {
        engine_children.push(
            div().text_sm().text_color(rgb(p.text_muted)).child(
                "The built-in engine covers MP4/MOV/M4V and JPEG; other formats need ExifTool.",
            ),
        );
    }

    let mut apply = button("Apply engine", p.accent, p.on_accent);
    let e = entity.clone();
    apply.interactivity().element_id = Some("engine-apply".into());
    apply.interactivity().on_click(move |_: &ClickEvent, _window: &mut Window, cx: &mut gpui::App| {
        e.update(cx, |this, _| {
            let choice = this.state.engine_choice.clone();
            this.state.engine = create_engine(&choice);
            this.state.engine_version = this.state.engine.version();
            this.state.settings.metadata_engine = choice.clone();
            save_settings(&this.state.settings);
            this.state.toast = Some((format!("Engine set to {}.", this.state.engine.label()), false));
            this.state.toast_until = std::time::Instant::now() + std::time::Duration::from_secs(3);
        });
    });
    engine_children.push(div().child(apply));
    page = page.child(div().child(card(Some("Metadata engine"), engine_children)));

    // Defaults toggles.
    let mut backup_cb = checkbox_cell(state.settings.backup_before_write);
    let e = entity.clone();
    backup_cb.interactivity().element_id = Some("default-backup-cb".into());
    backup_cb.interactivity().on_click(move |_: &ClickEvent, _window: &mut Window, cx: &mut gpui::App| {
        e.update(cx, |this, _| {
            this.state.settings.backup_before_write = !this.state.settings.backup_before_write;
            save_settings(&this.state.settings);
        });
    });
    let mut backup_label = div().text_sm().cursor_pointer()
        .child("Create .bak backups before every write");
    let e = entity.clone();
    backup_label.interactivity().element_id = Some("default-backup-label".into());
    backup_label.interactivity().on_click(move |_: &ClickEvent, _window: &mut Window, cx: &mut gpui::App| {
        e.update(cx, |this, _| {
            this.state.settings.backup_before_write = !this.state.settings.backup_before_write;
            save_settings(&this.state.settings);
        });
    });

    let mut recursive_cb = checkbox_cell(state.settings.recursive_scan);
    let e = entity.clone();
    recursive_cb.interactivity().element_id = Some("default-recursive-cb".into());
    recursive_cb.interactivity().on_click(move |_: &ClickEvent, _window: &mut Window, cx: &mut gpui::App| {
        e.update(cx, |this, _| {
            this.state.settings.recursive_scan = !this.state.settings.recursive_scan;
            save_settings(&this.state.settings);
        });
    });
    let mut recursive_label = div().text_sm().cursor_pointer()
        .child("Scan subfolders by default");
    let e = entity.clone();
    recursive_label.interactivity().element_id = Some("default-recursive-label".into());
    recursive_label.interactivity().on_click(move |_: &ClickEvent, _window: &mut Window, cx: &mut gpui::App| {
        e.update(cx, |this, _| {
            this.state.settings.recursive_scan = !this.state.settings.recursive_scan;
            save_settings(&this.state.settings);
        });
    });

    page = page.child(div().mt_3().child(card(Some("Defaults"), vec![
        div().flex().flex_row().items_center().gap_2().child(backup_cb).child(backup_label),
        div().flex().flex_row().items_center().gap_2().child(recursive_cb).child(recursive_label),
    ])));

    page = page.child(div().mt_3().child(card(Some("About"), vec![
        div().text_sm().child(format!(
            "{APP_NAME} v{} — Rust port of the MD Studio desktop app.",
            env!("CARGO_PKG_VERSION")
        )),
        div().text_sm().text_color(rgb(p.text_muted)).child(
            "Same engines, same mismatch rules, same backup flow. Built for Preetthee.",
        ),
    ])));
    page
}
