# Backend sidecar staging

The PyInstaller **onedir** backend is staged here for Tauri `externalBin`:

- `binaries/catfinder-backend-<target-triple>.exe` — the target-suffixed source
  binary (build input). Tauri maps the unsuffixed `externalBin` name
  `catfinder-backend` to `catfinder-backend.exe` beside `CatFinder.exe` at
  runtime.
- `_internal/` — the PyInstaller onedir dependency directory, which must be a
  sibling of the sidecar executable (it is copied beside `CatFinder.exe` via
  `bundle.resources` or a `beforeBundleCommand` step).

Produce the onedir with `pyinstaller catfinder-backend.spec` (from `backend/`).
The exact staging + ZIP layout is asserted by `release-windows.yml`.
