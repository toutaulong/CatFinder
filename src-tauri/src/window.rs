// SPDX-FileCopyrightText: 2026 Artem Kosianchuk
// SPDX-License-Identifier: GPL-3.0-or-later

//! Window lifecycle: close-confirm during an active run, and title updates.

use tauri::{Manager, Runtime, WindowEvent};
use tauri_plugin_dialog::{DialogExt, MessageDialogKind};

pub fn on_window_event<R: Runtime>(window: &tauri::Window<R>, event: &WindowEvent) {
    if let WindowEvent::CloseRequested { api, .. } = event {
        let state = window.app_handle().state::<crate::lifecycle::AppState>();
        let run_id = { *state.lifecycle.active_run.blocking_lock() };
        let Some(run_id) = run_id else {
            return; // no active run: close proceeds
        };
        api.prevent_close();
        let app = window.app_handle().clone();
        app.dialog()
            .message("A run is in progress. Cancel it and close? The run will be cancelled into a resumable state.")
            .title("Close CatFinder")
            .kind(MessageDialogKind::Warning)
            .show(move |confirmed| {
                if confirmed {
                    let app = app.clone();
                    tauri::async_runtime::spawn(async move {
                        crate::lifecycle::cancel_and_exit(&app, run_id).await;
                    });
                }
            });
    }
}

/// Apply the persisted fullscreen preference immediately (Settings checkbox).
#[tauri::command]
pub fn set_fullscreen(app: tauri::AppHandle, enabled: bool) {
    if let Some(window) = app.get_webview_window("main") {
        let _ = window.set_fullscreen(enabled);
    }
}

/// Toggle fullscreen at runtime (F11); returns the new state.
#[tauri::command]
pub fn toggle_fullscreen(app: tauri::AppHandle) -> bool {
    if let Some(window) = app.get_webview_window("main") {
        let current = window.is_fullscreen().unwrap_or(false);
        let _ = window.set_fullscreen(!current);
        !current
    } else {
        false
    }
}

/// Whether the main window is currently fullscreen (drives the window controls).
#[tauri::command]
pub fn is_fullscreen(app: tauri::AppHandle) -> bool {
    app.get_webview_window("main")
        .and_then(|w| w.is_fullscreen().ok())
        .unwrap_or(false)
}

/// Minimize the main window (duplicate of the native titlebar button, shown
/// while fullscreen so the user can leave fullscreen without F11).
#[tauri::command]
pub fn minimize_window(app: tauri::AppHandle) {
    if let Some(window) = app.get_webview_window("main") {
        let _ = window.minimize();
    }
}

/// Maximize/restore the main window (duplicate of the native titlebar button).
#[tauri::command]
pub fn toggle_maximize(app: tauri::AppHandle) {
    if let Some(window) = app.get_webview_window("main") {
        if window.is_maximized().unwrap_or(false) {
            let _ = window.unmaximize();
        } else {
            let _ = window.maximize();
        }
    }
}

/// Close the main window (runs the normal close-request flow, including the
/// active-run confirmation dialog).
#[tauri::command]
pub fn close_window(app: tauri::AppHandle) {
    if let Some(window) = app.get_webview_window("main") {
        let _ = window.close();
    }
}
