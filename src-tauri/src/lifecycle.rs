// SPDX-FileCopyrightText: 2026 Artem Kosianchuk
// SPDX-License-Identifier: GPL-3.0-or-later

//! Shell-owned lifecycle: active-run identity, the state-derived poll loop,
//! and sleep/title/close reconciliation. Lives in Rust so it survives webview
//! navigation.

use std::sync::Arc;
use std::time::Duration;

use tauri::{AppHandle, Emitter, Manager, State};
use tauri_plugin_dialog::{DialogExt, MessageDialogKind};
use tokio::sync::Mutex;

use crate::runtime::Handshake;
use crate::sidecar::SidecarKill;
use crate::sleep::SleepController;

/// Managed application state (Send + Sync + 'static).
pub struct AppState {
    pub runtime: Mutex<Option<Handshake>>,
    pub sidecar: Mutex<Option<SidecarKill>>,
    pub lifecycle: LifecycleController,
    pub prevent_sleep: Mutex<bool>,
    pub output_root: Mutex<Option<String>>,
    pub startup_error: Mutex<Option<String>>,
}

impl Default for AppState {
    fn default() -> Self {
        Self {
            runtime: Mutex::new(None),
            sidecar: Mutex::new(None),
            lifecycle: LifecycleController::default(),
            prevent_sleep: Mutex::new(true),
            output_root: Mutex::new(None),
            startup_error: Mutex::new(None),
        }
    }
}

/// Shared controller held by both the poll loop and `set_active_run`.
#[derive(Clone)]
pub struct LifecycleController {
    pub active_run: Arc<Mutex<Option<i64>>>,
    pub inhibit: Arc<Mutex<Option<SleepController>>>,
}

impl Default for LifecycleController {
    fn default() -> Self {
        Self {
            active_run: Arc::new(Mutex::new(None)),
            inhibit: Arc::new(Mutex::new(None)),
        }
    }
}

/// The webview reports the current run id (the only source of run identity:
/// the backend exposes no global GET /runs).
#[tauri::command]
pub fn set_active_run(state: State<AppState>, run_id: Option<i64>) {
    let mut guard = state.lifecycle.active_run.blocking_lock();
    *guard = run_id;
}

/// The webview reports the persisted sleep preference.
#[tauri::command]
pub fn set_prevent_sleep(state: State<AppState>, enabled: bool) {
    *state.prevent_sleep.blocking_lock() = enabled;
    if !enabled {
        // Release any held execution-state lease immediately when disabling.
        let mut guard = state.lifecycle.inhibit.blocking_lock();
        if let Some(c) = guard.take() {
            c.release();
        }
    }
}

/// The webview reports the persisted output folder (for open_folder containment).
#[tauri::command]
pub fn set_output_root(state: State<AppState>, root: Option<String>) {
    *state.output_root.blocking_lock() = root;
}

/// The webview queries a fatal shell startup error (surfaced in the UI).
#[tauri::command]
pub fn startup_error(state: State<AppState>) -> Option<String> {
    state.startup_error.blocking_lock().clone()
}

/// Restart the whole app (re-runs setup: respawns the sidecar and reattempts
/// the handshake), used by the startup-error card.
#[tauri::command]
pub fn restart(app: AppHandle) {
    app.restart();
}

/// A single poll of the run status + counters.
#[derive(Clone, Debug)]
struct RunStatus {
    status: String,
    discovered: i64,
    downloaded: i64,
    failed: i64,
}

/// Owned ('static) poller: reads the run status on a fixed interval, drives the
/// sleep controller (respecting the user's `prevent_sleep` preference), sets the
/// native window title, and emits `run-state`/`title-progress` events.
pub async fn poll_loop(app: AppHandle, controller: Arc<LifecycleController>) {
    loop {
        tokio::time::sleep(Duration::from_secs(2)).await;

        // Short-lived state access; locks released before any network await.
        let run_id = { *controller.active_run.lock().await };
        let handshake = {
            let state = app.state::<AppState>();
            let guard = state.runtime.lock().await;
            guard.clone()
        };
        let Some(handshake) = handshake else {
            release_inhibition(&controller).await;
            continue;
        };

        let Some(id) = run_id else {
            release_inhibition(&controller).await;
            continue;
        };

        let prevent_sleep = { *app.state::<AppState>().prevent_sleep.lock().await };

        let Ok(run) = run_status(&handshake, id).await else {
            // Backend loss or transient error: release inhibition.
            release_inhibition(&controller).await;
            continue;
        };

        match run.status.as_str() {
            "running" => {
                if prevent_sleep {
                    acquire_inhibition(&controller).await;
                } else {
                    release_inhibition(&controller).await;
                }
                let _ = app.emit("run-state", "running");
                set_title(&app, &run);
            }
            "paused" | "cancelled" | "crashed" | "finished" => {
                release_inhibition(&controller).await;
                let _ = app.emit("run-state", run.status.as_str());
                set_title(&app, &run);
                let mut guard = controller.active_run.lock().await;
                *guard = None;
            }
            _ => {}
        }
    }
}

fn set_title(app: &AppHandle, run: &RunStatus) {
    let label = match run.status.as_str() {
        "running" => format!("CatFinder — {} downloaded", run.downloaded),
        s => format!("CatFinder — {s}"),
    };
    if let Some(window) = app.get_webview_window("main") {
        let _ = window.set_title(&label);
    }
    let _ = app.emit(
        "title-progress",
        serde_json::json!({
            "status": run.status,
            "discovered": run.discovered,
            "downloaded": run.downloaded,
            "failed": run.failed,
        }),
    );
}

/// Cancel the active run, wait for a terminal status, then exit (close flow).
pub async fn cancel_and_exit<R: tauri::Runtime>(app: &tauri::AppHandle<R>, run_id: i64) {
    let handshake = {
        let state = app.state::<AppState>();
        let guard = state.runtime.lock().await;
        guard.clone()
    };
    let mut terminal = false;
    if let Some(h) = handshake {
        let client = reqwest::Client::new();
        // Request cancellation; the result is verified by the terminal poll below.
        let _ = client
            .post(format!("{}/runs/{}/cancel", h.base_url(), run_id))
            .header("Authorization", format!("Bearer {}", h.token))
            .timeout(Duration::from_secs(5))
            .send()
            .await;

        for _ in 0..20 {
            if let Ok(run) = run_status(&h, run_id).await {
                if matches!(run.status.as_str(), "cancelled" | "crashed" | "finished") {
                    terminal = true;
                    break;
                }
            }
            tokio::time::sleep(Duration::from_millis(500)).await;
        }
    }

    if terminal {
        app.exit(0);
        return;
    }

    // No runtime (backend lost) or cancellation could not be confirmed: confirm
    // before force-closing, never exit silently.
    let app_for_dialog = app.clone();
    app.dialog()
        .message("CatFinder couldn't confirm the run was cancelled. Close anyway? It may not be resumable.")
        .title("Close CatFinder")
        .kind(MessageDialogKind::Warning)
        .show(move |confirmed| {
            if confirmed {
                app_for_dialog.exit(0);
            }
        });
}

async fn run_status(h: &Handshake, run_id: i64) -> Result<RunStatus, ()> {
    let client = reqwest::Client::new();
    let resp = client
        .get(format!("{}/runs/{}", h.base_url(), run_id))
        .header("Authorization", format!("Bearer {}", h.token))
        .timeout(Duration::from_secs(3))
        .send()
        .await
        .map_err(|_| ())?;
    if !resp.status().is_success() {
        return Err(());
    }
    let value: serde_json::Value = resp.json().await.map_err(|_| ())?;
    let status = value
        .get("status")
        .and_then(|s| s.as_str())
        .map(str::to_owned)
        .ok_or(())?;
    let counters = value.get("counters");
    let get = |k: &str| {
        counters
            .and_then(|c| c.get(k))
            .and_then(|v| v.as_i64())
            .unwrap_or(0)
    };
    Ok(RunStatus {
        status,
        discovered: get("discovered"),
        downloaded: get("downloaded"),
        failed: get("failed"),
    })
}

async fn acquire_inhibition(controller: &LifecycleController) {
    let mut guard = controller.inhibit.lock().await;
    if guard.is_none() {
        let c = SleepController::start();
        c.acquire();
        *guard = Some(c);
    }
}

async fn release_inhibition(controller: &LifecycleController) {
    let mut guard = controller.inhibit.lock().await;
    if let Some(c) = guard.take() {
        c.release();
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn controller_clone_shares_active_run() {
        // The poll loop and set_active_run must observe the same state; cloning
        // the controller shares its Arc<Mutex> fields.
        let a = LifecycleController::default();
        let b = a.clone();
        *a.active_run.blocking_lock() = Some(42);
        assert_eq!(*b.active_run.blocking_lock(), Some(42));
        *b.active_run.blocking_lock() = None;
        assert!(a.active_run.blocking_lock().is_none());
    }
}
