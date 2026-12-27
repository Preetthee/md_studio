//! UI dispatch and shared widgets — Charcoal & Amber theme on gpui.
//!
//! The root `App` entity implements `Render`; background scan/batch threads
//! stream events that a polling task in `App::new` drains every 100 ms.
//! Naming rule: "Preetthee", never "owner".

pub mod editor;
pub mod explorer;
pub mod misc;

use std::time::{Duration, Instant};

use gpui::{
    div, px, rgb, prelude::*, ClickEvent, Context, Div, Entity, IntoElement, Render, Window,
};

use crate::config::{palette, APP_NAME};
use crate::state::AppState;

pub const NAV_ITEMS: [(&str, &str); 6] = [
    ("dashboard", "Dashboard"),
    ("explorer", "File Explorer"),
    ("editor", "Metadata Editor"),
    ("monitor", "Monitor"),
    ("history", "History"),
    ("settings", "Settings"),
];

/// The root view. Owns all application state; every interaction flows
/// through `Entity<App>::update`, which repaints the window.
pub struct App {
    pub state: AppState,
}

impl App {
    pub fn new(cx: &mut Context<Self>) -> Self {
        let (settings, _path) = crate::settings::load_settings();
        crate::config::set_theme(&settings.appearance);
        let engine = crate::engine::create_engine(&settings.metadata_engine);
        let engine_version = engine.version();
        let state = AppState::new(settings, engine, engine_version);

        // Poll background scan/batch events; entity updates repaint.
        cx.spawn(async move |this, cx| {
            loop {
                this.update(cx, |this, cx| {
                    crate::state::poll_scan(&mut this.state);
                    crate::state::poll_batch(&mut this.state);
                    crate::state::poll_thumbs(&mut this.state);
                    if this.state.toast.is_some() && Instant::now() > this.state.toast_until {
                        this.state.toast = None;
                    }
                    cx.notify();
                });
                cx.background_executor()
                    .timer(Duration::from_millis(100))
                    .await;
            }
        })
        .detach();

        App { state }
    }
}

impl Render for App {
    fn render(&mut self, window: &mut Window, cx: &mut Context<Self>) -> impl IntoElement {
        let p = palette();
        let entity = cx.entity();

        let mut root = div()
            .size_full()
            .flex()
            .bg(rgb(p.bg))
            .text_color(rgb(p.text));

        root = root.child(sidebar(&self.state, entity.clone()));

        let mut content = div().flex_1().flex_col().overflow_hidden().px_4().py_3();
        content = content.child(match self.state.nav {
            "explorer" => explorer::page(&mut self.state, entity.clone(), window),
            "editor" => editor::page(&mut self.state, entity.clone()),
            "monitor" => misc::monitor(&mut self.state, entity.clone()),
            "history" => misc::history(&mut self.state, entity.clone()),
            "settings" => misc::settings(&mut self.state, entity.clone()),
            _ => misc::dashboard(&mut self.state, entity.clone()),
        });
        root = root.child(content);

        if self.state.confirm.is_some() {
            root = root.child(explorer::confirm_modal(&mut self.state, entity.clone()));
        }
        if self.state.restore.is_some() {
            root = root.child(misc::restore_modal(&mut self.state, entity.clone()));
        }
        if self.state.bak_delete.is_some() {
            root = root.child(explorer::bak_modal(&mut self.state, entity.clone()));
        }
        root
    }
}

// --- shared widgets -----------------------------------------------------------

/// Sidebar navigation column.
pub fn sidebar(state: &AppState, entity: Entity<App>) -> Div {
    let p = palette();
    let mut col = div()
        .w(px(210.0))
        .h_full()
        .flex()
        .flex_col()
        .gap_1()
        .bg(rgb(p.sidebar))
        .px_4()
        .py_4();

    col = col.child(
        div()
            .mb_3()
            .child(div().text_lg().font_weight(gpui::FontWeight::BOLD).text_color(rgb(p.accent)).child(APP_NAME))
            .child(
                div()
                    .text_sm()
                    .text_color(rgb(p.text_muted))
                    .child(format!("v{}", env!("CARGO_PKG_VERSION"))),
            ),
    );

    for (key, label) in NAV_ITEMS.iter() {
        let active = state.nav == *key;
        let e = entity.clone();
        let nav = *key;
        let mut btn = div()
            .px_3()
            .py_2()
            .rounded_sm()
            .cursor_pointer()
            .text_color(if active { rgb(p.on_accent) } else { rgb(p.text) })
            .when(active, |this| {
                this.bg(rgb(p.accent)).font_weight(gpui::FontWeight::BOLD)
            })
            .hover(|this| {
                if active {
                    this
                } else {
                    this.bg(rgb(p.hover_bg))
                }
            })
            .child(*label);
        btn.interactivity().element_id = Some(format!("nav-{nav}").into());
        btn.interactivity().on_click(move |_: &ClickEvent, _window: &mut Window, cx: &mut gpui::App| {
            e.update(cx, |this, _| this.state.nav = nav);
        });
        col = col.child(btn);
    }

    if let Some(batch) = state.batch.as_ref().filter(|b| b.running) {
        let fraction = if batch.total == 0 {
            0.0
        } else {
            batch.index as f32 / batch.total as f32
        };
        col = col
            .child(div().mt_3().border_t_1().border_color(rgb(p.border)))
            .child(
                div()
                    .mt_2()
                    .text_sm()
                    .text_color(rgb(p.text_muted))
                    .child(if batch.paused { "Batch paused" } else { "Batch running…" }),
            )
            .child(progress_bar(fraction));
    }

    col = col
        .child(div().flex_1())
        .child(
            div()
                .text_sm()
                .text_color(rgb(p.text_muted))
                .child("Made for Preetthee"),
        );
    col
}

/// Page header with title and subtitle.
pub fn page_header(title: &str, subtitle: &str) -> Div {
    let p = palette();
    div()
        .mb_3()
        .border_b_1()
        .border_color(rgb(p.border))
        .pb_2()
        .child(div().text_xl().font_weight(gpui::FontWeight::BOLD).child(title.to_owned()))
        .child(div().text_sm().text_color(rgb(p.text_muted)).child(subtitle.to_owned()))
}

/// Toast banner shown under the page header. Returns `None` when no toast
/// is active or it has expired.
pub fn toast(state: &mut AppState, entity: Entity<App>) -> Option<Div> {
    let (text, is_error) = state.toast.clone()?;
    if Instant::now() > state.toast_until {
        state.toast = None;
        return None;
    }
    let p = palette();
    let fill = if is_error { p.red } else { p.green };
    let banner = div()
        .mb_2()
        .flex()
        .flex_row()
        .items_center()
        .justify_between()
        .rounded_sm()
        .bg(rgb(fill))
        .px_3()
        .py_2()
        .text_color(rgb(p.on_accent))
        .font_weight(gpui::FontWeight::BOLD)
        .child(text);
    let e = entity;
    let mut dismiss = div()
        .cursor_pointer()
        .text_sm()
        .underline()
        .child("Dismiss");
    dismiss.interactivity().element_id = Some("toast-dismiss".into());
    dismiss.interactivity().on_click(move |_: &ClickEvent, _window: &mut Window, cx: &mut gpui::App| {
        e.update(cx, |this, _| this.state.toast = None);
    });
    Some(banner.child(dismiss))
}

/// Rounded card with an optional title.
pub fn card(title: Option<&str>, children: Vec<Div>) -> Div {
    let p = palette();
    let mut card = div()
        .flex()
        .flex_col()
        .gap_2()
        .bg(rgb(p.card))
        .border_1()
        .border_color(rgb(p.border))
        .rounded_md()
        .px_4()
        .py_3();
    if let Some(title) = title {
        card = card.child(
            div()
                .font_weight(gpui::FontWeight::BOLD)
                .text_color(rgb(p.text))
                .child(title.to_owned()),
        );
    }
    for child in children {
        card = card.child(child);
    }
    card
}

/// Statistic tile for the dashboard.
pub fn stat(label: &str, value: &str, color: u32) -> Div {
    let p = palette();
    div()
        .flex()
        .flex_col()
        .bg(rgb(p.card))
        .border_1()
        .border_color(rgb(p.border))
        .rounded_md()
        .px_4()
        .py_3()
        .child(div().text_sm().text_color(rgb(p.text_muted)).child(label.to_owned()))
        .child(
            div()
                .text_xl()
                .font_weight(gpui::FontWeight::BOLD)
                .text_color(rgb(color))
                .child(value.to_owned()),
        )
}

/// Amber progress bar for the given 0..=1 fraction.
pub fn progress_bar(fraction: f32) -> Div {
    let p = palette();
    let fraction = fraction.clamp(0.0, 1.0);
    div()
        .w_full()
        .h(px(6.0))
        .rounded_full()
        .bg(rgb(p.border))
        .overflow_hidden()
        .child(
            div()
                .h_full()
                .w(gpui::relative(fraction))
                .bg(rgb(p.accent)),
        )
}

/// Spinning-glyph frame; advances every 100 ms so polling repaints animate it.
pub fn spinner_glyph() -> char {
    const FRAMES: [char; 4] = ['◐', '◓', '◑', '◒'];
    let idx = (Instant::now().elapsed().as_millis() / 100) as usize % FRAMES.len();
    FRAMES[idx]
}
