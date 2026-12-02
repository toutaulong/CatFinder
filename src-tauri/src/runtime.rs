// SPDX-FileCopyrightText: 2026 Artem Kosianchuk
// SPDX-License-Identifier: GPL-3.0-or-later

//! Runtime handshake: the exact four-field port.json and authenticated /health.

use std::path::Path;
use std::time::Duration;

use serde::Deserialize;

#[derive(Debug, Clone, Deserialize)]
pub struct Handshake {
    pub port: u16,
    /// Required by the four-field port.json contract; not otherwise consumed.
    #[allow(dead_code)]
    pub pid: u32,
    pub token: String,
    pub started_at: String,
}

#[derive(Debug)]
pub enum HandshakeError {
    Missing,
    Malformed,
    UnexpectedFields,
}

impl std::fmt::Display for HandshakeError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(f, "{self:?}")
    }
}

impl std::error::Error for HandshakeError {}

#[derive(Debug)]
pub enum HealthError {
    Http(reqwest::Error),
    Status(u16),
    Mismatch,
}

impl std::fmt::Display for HealthError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            HealthError::Http(e) => write!(f, "health check failed: {e}"),
            HealthError::Status(s) => write!(f, "health check returned status {s}"),
            HealthError::Mismatch => write!(f, "health check started_at did not match port.json"),
        }
    }
}

impl std::error::Error for HealthError {}

impl Handshake {
    pub fn base_url(&self) -> String {
        format!("http://127.0.0.1:{}", self.port)
    }
}

/// Resolve the runtime directory exactly like the backend's ipc.runtime_dir().
pub fn runtime_dir() -> std::path::PathBuf {
    if let Ok(dir) = std::env::var("CATFINDER_RUNTIME_DIR") {
        return std::path::PathBuf::from(dir);
    }
    #[cfg(target_os = "windows")]
    let base = std::env::var("APPDATA")
        .map(std::path::PathBuf::from)
        .unwrap_or_else(|_| dirs::home_dir().unwrap_or_default());
    #[cfg(not(target_os = "windows"))]
    let base = std::env::var("XDG_DATA_HOME")
        .map(std::path::PathBuf::from)
        .unwrap_or_else(|_| {
            dirs::home_dir()
                .unwrap_or_default()
                .join(".local")
                .join("share")
        });
    base.join("CatFinder").join("runtime")
}

/// Read and validate port.json: exactly `{port, pid, token, started_at}`.
pub fn read_handshake(dir: &Path) -> Result<Option<Handshake>, HandshakeError> {
    let path = dir.join("port.json");
    let text = match std::fs::read_to_string(&path) {
        Ok(t) => t,
        Err(_) => return Ok(None),
    };
    let value: serde_json::Value =
        serde_json::from_str(&text).map_err(|_| HandshakeError::Malformed)?;
    let obj = value.as_object().ok_or(HandshakeError::Malformed)?;
    let fields: std::collections::BTreeSet<&str> = obj.keys().map(String::as_str).collect();
    let expected = ["port", "pid", "token", "started_at"]
        .into_iter()
        .collect::<std::collections::BTreeSet<_>>();
    if fields != expected {
        return Err(HandshakeError::UnexpectedFields);
    }
    let handshake: Handshake =
        serde_json::from_value(value).map_err(|_| HandshakeError::Malformed)?;
    Ok(Some(handshake))
}

/// Poll port.json, then verify an authenticated /health with the exact Host.
pub async fn wait_ready(dir: &Path, timeout: Duration) -> Result<Handshake, HandshakeError> {
    let deadline = tokio::time::Instant::now() + timeout;
    loop {
        // A transient malformed/stale port.json must not abort readiness; keep
        // polling until the deadline instead of surfacing a fatal error.
        if let Ok(Some(h)) = read_handshake(dir) {
            if health_ok(&h).await.is_ok() {
                return Ok(h);
            }
        }
        if tokio::time::Instant::now() >= deadline {
            return Err(HandshakeError::Missing);
        }
        tokio::time::sleep(Duration::from_millis(100)).await;
    }
}

pub async fn health_ok(h: &Handshake) -> Result<(), HealthError> {
    let client = reqwest::Client::new();
    let resp = client
        .get(format!("{}/health", h.base_url()))
        .header("Authorization", format!("Bearer {}", h.token))
        .header("Host", format!("127.0.0.1:{}", h.port))
        .timeout(Duration::from_secs(3))
        .send()
        .await
        .map_err(HealthError::Http)?;
    if !resp.status().is_success() {
        return Err(HealthError::Status(resp.status().as_u16()));
    }
    // Identity check: the health response's started_at must match port.json.
    let value: serde_json::Value = resp.json().await.map_err(|_| HealthError::Mismatch)?;
    let started = value.get("started_at").and_then(|v| v.as_str());
    if started == Some(h.started_at.as_str()) {
        Ok(())
    } else {
        Err(HealthError::Mismatch)
    }
}

/// Subset of GET /settings the shell needs to drive sleep + path containment.
#[derive(Debug)]
pub struct ShellSettings {
    pub prevent_sleep: bool,
    pub fullscreen: bool,
    pub output_root: Option<String>,
}

pub async fn fetch_settings(h: &Handshake) -> Result<ShellSettings, ()> {
    let client = reqwest::Client::new();
    let resp = client
        .get(format!("{}/settings", h.base_url()))
        .header("Authorization", format!("Bearer {}", h.token))
        .timeout(Duration::from_secs(3))
        .send()
        .await
        .map_err(|_| ())?;
    if !resp.status().is_success() {
        return Err(());
    }
    let value: serde_json::Value = resp.json().await.map_err(|_| ())?;
    Ok(ShellSettings {
        prevent_sleep: value
            .get("prevent_sleep")
            .and_then(|v| v.as_bool())
            .unwrap_or(true),
        fullscreen: value
            .get("fullscreen")
            .and_then(|v| v.as_bool())
            .unwrap_or(true),
        output_root: value
            .get("output_root")
            .and_then(|v| v.as_str())
            .map(str::to_owned),
    })
}

/// In-memory runtime configuration delivered to the webview only.
#[derive(serde::Serialize)]
pub struct RuntimeConfig {
    pub base_url: String,
    pub token: String,
}

#[tauri::command]
pub fn runtime_config(state: tauri::State<crate::lifecycle::AppState>) -> Option<RuntimeConfig> {
    let handshake = state.runtime.blocking_lock().clone()?;
    Some(RuntimeConfig {
        base_url: handshake.base_url(),
        token: handshake.token,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::fs;

    fn dir(name: &str) -> std::path::PathBuf {
        let p = std::env::temp_dir().join(format!("catfinder-{name}-{}", std::process::id()));
        let _ = fs::remove_dir_all(&p);
        fs::create_dir_all(&p).unwrap();
        p
    }

    #[test]
    fn reads_valid_four_field_handshake() {
        let d = dir("rt-ok");
        fs::write(
            d.join("port.json"),
            r#"{"port":49152,"pid":1234,"token":"abcdefghijklmnopqrstuvwxyz012345","started_at":"2026-01-01T00:00:00Z"}"#,
        )
        .unwrap();
        let h = read_handshake(&d).unwrap().unwrap();
        assert_eq!(h.port, 49152);
        assert_eq!(h.pid, 1234);
        let _ = fs::remove_dir_all(&d);
    }

    #[test]
    fn rejects_extra_fields() {
        let d = dir("rt-extra");
        fs::write(
            d.join("port.json"),
            r#"{"port":1,"pid":1,"token":"x","started_at":"z","running":true}"#,
        )
        .unwrap();
        assert!(read_handshake(&d).is_err());
        let _ = fs::remove_dir_all(&d);
    }

    #[test]
    fn returns_none_when_missing() {
        let d = dir("rt-none");
        assert!(read_handshake(&d).unwrap().is_none());
        let _ = fs::remove_dir_all(&d);
    }
}
