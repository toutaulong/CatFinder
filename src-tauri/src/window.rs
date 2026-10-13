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
