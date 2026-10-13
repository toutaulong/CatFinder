// SPDX-FileCopyrightText: 2026 Artem Kosianchuk
// SPDX-License-Identifier: GPL-3.0-or-later

//! Native open actions: folder selection, open-folder, open-external, and the
//! bundled legal files. All local paths use root containment + allowlists.

use std::path::Path;

use tauri::{AppHandle, Manager};
use tauri_plugin_opener::OpenerExt;

pub fn within_root(root: &Path, target: &Path) -> bool {
    // Canonicalize both to resolve `..` segments and symlinks, and fail closed
    // when either path cannot be resolved — so containment cannot be bypassed
    // by a non-existent or traversing target.
    match (root.canonicalize(), target.canonicalize()) {
        (Ok(r), Ok(t)) => t.starts_with(&r),
        _ => false,
    }
}

pub fn is_allowed_external(url: &str) -> bool {
    url.starts_with("https://")
}

#[tauri::command]
pub fn pick_folder(app: AppHandle) -> Option<String> {
    use tauri_plugin_dialog::DialogExt;
    let file = app.dialog().file().blocking_pick_folder();
    file.and_then(|f| f.into_path().ok())
        .map(|p| p.to_string_lossy().to_string())
}

#[tauri::command]
pub fn open_folder(app: AppHandle, path: String) -> Result<(), String> {
    let state = app.state::<crate::lifecycle::AppState>();
    let root = state.output_root.blocking_lock().clone();
    let root = root.ok_or("output folder is not configured")?;
    let target = Path::new(&path);
    if !within_root(Path::new(&root), target) {
        return Err("blocked path: outside the configured output folder".into());
    }
    app.opener()
        .open_path(path, None::<&str>)
        .map_err(|e| e.to_string())
}

#[tauri::command]
pub fn open_external(app: AppHandle, url: String) -> Result<(), String> {
    if !is_allowed_external(&url) {
        return Err("blocked URL: only https is allowed".into());
    }
    app.opener()
        .open_url(url, None::<&str>)
        .map_err(|e| e.to_string())
}

#[tauri::command]
pub fn open_license(app: AppHandle) -> Result<(), String> {
    open_resource(&app, "LICENSE")
}

#[tauri::command]
pub fn open_notices(app: AppHandle) -> Result<(), String> {
    open_resource(&app, "THIRD_PARTY_NOTICES.md")
}

#[tauri::command]
pub fn open_source(app: AppHandle) -> Result<(), String> {
    app.opener()
        .open_url("https://github.com/toutaulong/Catalytica", None::<&str>)
        .map_err(|e| e.to_string())
}

fn open_resource(app: &AppHandle, name: &str) -> Result<(), String> {
    let path = app
        .path()
        .resolve(name, tauri::path::BaseDirectory::Resource)
        .map_err(|e| e.to_string())?;
    app.opener()
        .open_path(path.to_string_lossy(), None::<&str>)
        .map_err(|e| e.to_string())
}

#[cfg(test)]
mod tests {
    use super::*;

    fn tmpdir(name: &str) -> std::path::PathBuf {
        let p = std::env::temp_dir().join(format!("cf-open-{name}-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&p);
        std::fs::create_dir_all(&p).unwrap();
        p
    }

    #[test]
    fn within_root_accepts_descendant() {
        let base = tmpdir("ok");
        std::fs::create_dir_all(base.join("out")).unwrap();
        assert!(within_root(&base, &base.join("out")));
        let _ = std::fs::remove_dir_all(&base);
    }

    #[test]
    fn within_root_rejects_escape() {
        let base = tmpdir("escape");
        std::fs::create_dir_all(&base).unwrap();
        assert!(!within_root(&base, &std::env::temp_dir()));
        let _ = std::fs::remove_dir_all(&base);
    }

    #[test]
    fn within_root_rejects_dotdot_traversal() {
        let base = tmpdir("dotdot");
        std::fs::create_dir_all(base.join("sub")).unwrap();
        let target = base.join("sub").join("..").join("..");
        assert!(!within_root(&base, &target));
        let _ = std::fs::remove_dir_all(&base);
    }

    #[test]
    fn external_allows_only_https() {
        assert!(is_allowed_external("https://example.com"));
        assert!(!is_allowed_external("http://example.com"));
        assert!(!is_allowed_external("file:///etc/passwd"));
    }
}
