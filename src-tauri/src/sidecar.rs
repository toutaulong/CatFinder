// SPDX-FileCopyrightText: 2026 Artem Kosianchuk
// SPDX-License-Identifier: GPL-3.0-or-later

//! One managed backend sidecar: spawn, reap, and observe termination.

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
        while let Some(event) = self.events.recv().await {
            if matches!(event, CommandEvent::Terminated(_)) {
                return Some(event);
            }
        }
        None
    }
}
