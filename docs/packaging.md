# Packaging (Windows)

CatFinder v0.1.0 ships as an **unsigned portable ZIP** for Windows 10/11 x64
(no installer). Windows SmartScreen may warn on first run because the build is
unsigned; this is expected and documented.

## Prerequisites

- Windows 10/11 x64, Rust 1.99.0, Node/npm, Python 3.11+, Tauri CLI 2.12.1, PyInstaller 6.22.3.

## Build steps

1. **Backend onedir** — `cd backend && pyinstaller catfinder-backend.spec`
   → `dist/catfinder-backend/` containing `catfinder-backend.exe` and its
   adjacent `_internal/` dependency directory.
2. **Frontend** — `cd frontend && npm ci && npm run build` → `dist/`.
3. **Stage the sidecar for compile-time only** — copy a target-suffixed
   placeholder to `src-tauri/binaries/catfinder-backend-<target-triple>.exe`
   (required by `externalBin` so `tauri-build` can resolve the sidecar). The
   real backend is assembled into the ZIP externally, not via `bundle.resources`.
4. **Tauri build** — `cd src-tauri && cargo tauri build --no-bundle
   --target x86_64-pc-windows-msvc`. `mainBinaryName` renames the output to
   `CatFinder.exe`; the shell-plugin resolver finds `catfinder-backend.exe`
   beside it at runtime.
5. **Assemble the portable ZIP** — `release-windows.yml` copies
   `CatFinder.exe`, `backend/dist/catfinder-backend/catfinder-backend.exe` and
   its adjacent `_internal/` directory, plus `LICENSE` and
   `THIRD_PARTY_NOTICES.md`, into a flat layout:

   ```
   CatFinder.exe
   catfinder-backend.exe
   _internal/
   data/
   assets/
   LICENSE
   THIRD_PARTY_NOTICES.md
   ```

   plus a SHA-256 checksum file and a file manifest.

## Signing

v0.1.0 is **unsigned**. Signing is deferred; SmartScreen guidance is in `README.md`.

## Verification

- Relocate the ZIP to a clean directory with spaces/non-ASCII characters and run
  without Python/Node/Rust installed.
- Confirm migrations, TLS, REST, WebSocket, file I/O, shutdown, crash recovery,
  and no orphan processes.
