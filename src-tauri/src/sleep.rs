// SPDX-FileCopyrightText: 2026 Artem Kosianchuk
// SPDX-License-Identifier: GPL-3.0-or-later

//! Windows execution-state sleep inhibition, owned by a dedicated native thread.
//!
//! `SetThreadExecutionState` returns the previous `EXECUTION_STATE` (not a
//! handle) and is thread-specific, so a single background thread owns the
//! calls and Rust state keeps only a Send+Sync controller.

use std::sync::mpsc::{channel, Receiver, Sender};

enum SleepMsg {
    Acquire,
    Release,
    Shutdown,
}

/// Send+Sync controller. Clone it to share the owner thread.
#[derive(Clone)]
pub struct SleepController {
    tx: Sender<SleepMsg>,
}

impl SleepController {
    pub fn start() -> Self {
        let (tx, rx) = channel::<SleepMsg>();
        std::thread::spawn(move || sleep_thread(rx));
        Self { tx }
    }

    pub fn acquire(&self) {
        let _ = self.tx.send(SleepMsg::Acquire);
    }

    pub fn release(&self) {
        let _ = self.tx.send(SleepMsg::Release);
    }
}

impl Drop for SleepController {
    fn drop(&mut self) {
        let _ = self.tx.send(SleepMsg::Shutdown);
    }
}

#[cfg(windows)]
fn sleep_thread(rx: Receiver<SleepMsg>) {
    use windows::Win32::System::Power::{
        SetThreadExecutionState, ES_CONTINUOUS, ES_SYSTEM_REQUIRED,
    };
    let mut active = false;
    for msg in rx {
        match msg {
            SleepMsg::Acquire => {
                if !active {
                    unsafe { SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED) };
                    active = true;
                }
            }
            SleepMsg::Release => {
                if active {
                    unsafe { SetThreadExecutionState(ES_CONTINUOUS) };
                    active = false;
                }
            }
            SleepMsg::Shutdown => {
                if active {
                    unsafe { SetThreadExecutionState(ES_CONTINUOUS) };
                }
                break;
            }
        }
    }
}

#[cfg(not(windows))]
fn sleep_thread(rx: Receiver<SleepMsg>) {
    // No-op on non-Windows development hosts.
    for _ in rx {}
}
