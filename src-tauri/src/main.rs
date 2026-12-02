// SPDX-FileCopyrightText: 2026 Artem Kosianchuk
// SPDX-License-Identifier: GPL-3.0-or-later
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod buildinfo;
mod lifecycle;
mod open;
mod runtime;
mod sidecar;
mod sleep;
mod window;

use std::sync::Arc;

use tauri::{Emitter, Manager};

use crate::lifecycle::AppState;

fn main() {
    tauri::Builder::default()
        .plugin(tauri_plugin_shell::init())
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_opener::init())
        .plugin(
            tauri_plugin_window_state::Builder::default()
                // Geometry is remembered; fullscreen and visibility are NOT, so
                // the persisted "open in fullscreen" preference and the splash
                // -> main reveal always win over the last window state.
                .with_state_flags(
                    tauri_plugin_window_state::StateFlags::SIZE
                        | tauri_plugin_window_state::StateFlags::POSITION
                        | tauri_plugin_window_state::StateFlags::MAXIMIZED,
                )
                .build(),
        )
        .manage(AppState::default())
        .setup(|app| {
            let handle = app.handle().clone();
            let started_at = std::time::Instant::now();

            // Persisted fullscreen preference, applied after the window is shown
            // (set_fullscreen on a hidden window is unreliable, especially on macOS).
            let mut fullscreen_pref: Option<bool> = None;

            // Startup is best-effort: a failure is surfaced to the webview via
            // the startup_error command rather than panicking into a hidden
            // window.
            let startup = (|| -> Result<(), String> {
                let sidecar = sidecar::SidecarHandle::spawn(&handle).map_err(|e| e.to_string())?;
                let (kill, observer) = sidecar.into_parts();
                {
                    let state = app.state::<AppState>();
                    *state.sidecar.blocking_lock() = Some(kill);
                }

                // Observe unexpected sidecar termination: clear the runtime and
                // tell the webview the backend is gone.
                let app_handle = handle.clone();
                tauri::async_runtime::spawn(async move {
                    observer.wait_termination().await;
                    let state = app_handle.state::<AppState>();
                    *state.runtime.blocking_lock() = None;
                    let _ = app_handle.emit("backend-lost", ());
                });

                let handshake = tauri::async_runtime::block_on(runtime::wait_ready(
                    &runtime::runtime_dir(),
                    std::time::Duration::from_secs(20),
                ))
                .map_err(|e| e.to_string())?;
                {
                    let state = app.state::<AppState>();
                    *state.runtime.blocking_lock() = Some(handshake.clone());
                }

                // Read the persisted prevent_sleep + output root for the poller
                // and path containment.
                if let Ok(settings) =
                    tauri::async_runtime::block_on(runtime::fetch_settings(&handshake))
                {
                    let state = app.state::<AppState>();
                    *state.prevent_sleep.blocking_lock() = settings.prevent_sleep;
                    *state.output_root.blocking_lock() = settings.output_root;
                    fullscreen_pref = Some(settings.fullscreen);
                }

                Ok(())
            })();

            // Keep the splash visible for at least ~2s (1s hold + 0.5s zoom +
            // 0.5s hold), then close it and reveal the main window.
            const SPLASH_MIN_MS: u64 = 2000;
            let elapsed_ms = started_at.elapsed().as_millis() as u64;
            if elapsed_ms < SPLASH_MIN_MS {
                std::thread::sleep(std::time::Duration::from_millis(SPLASH_MIN_MS - elapsed_ms));
            }
            if let Some(splash) = app.get_webview_window("splash") {
                let _ = splash.close();
            }
            if let Some(window) = app.get_webview_window("main") {
                let _ = window.show();
                if let Some(fullscreen) = fullscreen_pref {
                    let _ = window.set_fullscreen(fullscreen);
                }
            }

            match startup {
                Ok(()) => {
                    // The poller shares the managed controller so set_active_run
                    // and the poll loop observe the same active-run state.
                    let controller = Arc::new(app.state::<AppState>().lifecycle.clone());
                    let app_handle = handle.clone();
                    tauri::async_runtime::spawn(async move {
                        lifecycle::poll_loop(app_handle, controller).await;
                    });
                }
                Err(message) => {
                    let state = app.state::<AppState>();
                    *state.startup_error.blocking_lock() = Some(message);
                }
            }

            Ok(())
        })
        .invoke_handler(tauri::generate_handler![
            runtime::runtime_config,
            buildinfo::build_identity,
            open::pick_folder,
            open::open_folder,
            open::open_external,
            open::open_license,
            open::open_notices,
            open::open_source,
            lifecycle::set_active_run,
            lifecycle::set_prevent_sleep,
            lifecycle::set_output_root,
            lifecycle::startup_error,
            lifecycle::restart,
            window::set_fullscreen,
            window::toggle_fullscreen,
            window::is_fullscreen,
            window::minimize_window,
            window::toggle_maximize,
            window::close_window,
        ])
        .on_window_event(window::on_window_event)
        .build(tauri::generate_context!())
        .expect("error while building CatFinder")
        .run(|app_handle, event| {
            if let tauri::RunEvent::Exit = event {
                // run() finishes via std::process::exit, which skips destructors,
                // so this is the only reliable place to reap the sidecar.
                let state = app_handle.state::<AppState>();
                let mut guard = state.sidecar.blocking_lock();
                if let Some(mut sidecar) = guard.take() {
                    let _ = sidecar.kill();
                }
            }
        });
}
