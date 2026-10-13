// SPDX-FileCopyrightText: 2026 Artem Kosianchuk
// SPDX-License-Identifier: GPL-3.0-or-later

//! Build identity reported to the About screen.

use serde::Serialize;

pub const APP_VERSION: &str = env!("CARGO_PKG_VERSION");
pub const SCHEMA_VERSION: &str = "1";
pub const ARCHIVE_VERSION: &str = "1";
pub const SCORING_VERSION: &str = "1";

#[derive(Serialize)]
pub struct BuildIdentity {
    pub version: String,
    pub commit: String,
    pub schema_version: String,
    pub archive_version: String,
    pub scoring_version: String,
}

#[tauri::command]
pub fn build_identity() -> BuildIdentity {
    BuildIdentity {
        version: APP_VERSION.to_string(),
        commit: option_env!("GIT_COMMIT").unwrap_or("unknown").to_string(),
        schema_version: SCHEMA_VERSION.to_string(),
        archive_version: ARCHIVE_VERSION.to_string(),
        scoring_version: SCORING_VERSION.to_string(),
    }
}
