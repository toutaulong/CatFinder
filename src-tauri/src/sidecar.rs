// SPDX-FileCopyrightText: 2026 Artem Kosianchuk
// SPDX-License-Identifier: GPL-3.0-or-later

//! One managed backend sidecar: spawn, reap, and observe termination.

use std::fs::OpenOptions;
use std::io::Write;

use tauri::AppHandle;
use tauri_plugin_shell::process::{CommandChild, CommandEvent};
use tauri_plugin_shell::ShellExt;
use tokio::sync::mpsc::Receiver;

/// The spawned sidecar, before it is split into a kill handle + observer.
pub struct SidecarHandle {
    child: Option<CommandChild>,
    events: Receiver<CommandEvent>,
}

#[derive(Debug)]
pub enum SidecarError {
    Spawn(tauri_plugin_shell::Error),
    Kill(tauri_plugin_shell::Error),
}

impl std::fmt::Display for SidecarError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            SidecarError::Spawn(e) => write!(f, "sidecar spawn failed: {e}"),
            SidecarError::Kill(e) => write!(f, "sidecar kill failed: {e}"),
        }
    }
}

impl std::error::Error for SidecarError {}

impl SidecarHandle {
    pub fn spawn(app: &AppHandle) -> Result<Self, SidecarError> {
        let (events, child) = app
            .shell()
            .sidecar("catfinder-backend")
            .map_err(SidecarError::Spawn)?
            .args(["--origin", "http://tauri.localhost"])
            .spawn()
            .map_err(SidecarError::Spawn)?;
        Ok(Self {
            child: Some(child),
            events,
        })
    }

    /// Split into the application-lifetime kill handle and the termination
    /// observer. The receiver cannot be shared, so ownership is split once.
    pub fn into_parts(self) -> (SidecarKill, SidecarObserver) {
        (
            SidecarKill { child: self.child },
            SidecarObserver {
                events: self.events,
            },
        )
    }
}

/// Application-lifetime owner of the sidecar process (kills on drop).
pub struct SidecarKill {
    child: Option<CommandChild>,
}

impl SidecarKill {
    pub fn kill(&mut self) -> Result<(), SidecarError> {
        if let Some(child) = self.child.take() {
            child.kill().map_err(SidecarError::Kill)?;
        }
        Ok(())
    }
}

impl Drop for SidecarKill {
    fn drop(&mut self) {
        if let Some(child) = self.child.take() {
            let _ = child.kill();
        }
    }
}

/// Drains the termination receiver until the sidecar terminates.
pub struct SidecarObserver {
    events: Receiver<CommandEvent>,
}

impl SidecarObserver {
    pub async fn wait_termination(mut self) -> Option<CommandEvent> {
        // Capture the sidecar's stderr/stdout to a file so windowed launches
        // leave a diagnosable log even if the backend crashes before its own
        // file handler is set up (e.g. an uncaught Python traceback).
        let log_path = crate::runtime::runtime_dir().join("backend-stderr.log");
        let mut file = OpenOptions::new()
            .create(true)
            .append(true)
            .open(log_path)
            .ok();
        while let Some(event) = self.events.recv().await {
            match event {
                CommandEvent::Stderr(bytes) | CommandEvent::Stdout(bytes) => {
                    if let Some(f) = file.as_mut() {
                        let _ = f.write_all(&bytes);
                        let _ = f.write_all(b"\n");
                    }
                }
                CommandEvent::Terminated(payload) => {
                    return Some(CommandEvent::Terminated(payload));
                }
                _ => {}
            }
        }
        None
    }
}
