# Changelog

All notable changes to CatFinder are documented in this file. The app follows
semantic versioning; `schema_version`, `archive_version`, and `scoring_version`
are versioned separately from the application version.

## 0.1.0 — initial release

- Desktop shell (Tauri) launching a bundled PyInstaller backend sidecar.
- Discovery, scoring, retrieval, and archiving pipeline with the Iteration 1–6
  REST + WebSocket API and React UI.
- Authenticated loopback handshake with a per-launch bearer token.
- Manual review queue, datasets, manifests, and export.
- Windows 10/11 x64 portable ZIP (unsigned).
