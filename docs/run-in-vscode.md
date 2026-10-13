# Running CatFinder in VS Code

## Prerequisites

- Python 3.11+ (the backend declares `requires-python = ">=3.11"`).
- A virtualenv at `.venv` (created with `python3.12 -m venv .venv`).
- Node.js + npm (frontend).
- Rust 1.99.0 stable + the Tauri CLI 2.12.1 (shell).

## Recommended extensions

- Python
- Ruff
- Mypy Type Checker
- ESLint
- Tauri
- rust-analyzer

## First-time setup

1. Install the backend in editable mode:

   ```sh
   cd backend
   ../.venv/bin/pip install -e ".[dev]"
   ```

2. Create a local environment file from the repo root:

   ```sh
   cp .env.example .env
   ```

   Edit `.env` and set `CATFINDER_CONTACT_EMAIL` (mandatory) and, optionally,
   `CORE_API_KEY`.

## Running the backend

Start the API with uvicorn (auto-reload for development):

```sh
cd backend
../.venv/bin/uvicorn catfinder.app:create_app --factory --reload
```

Or run the CLI smoke check:

```sh
cd backend
../.venv/bin/python -m catfinder.main --self-check
```

## Frontend

```sh
cd frontend
npm ci
npm run dev          # Vite at http://127.0.0.1:5173
npm run test         # vitest
npm run lint
npm run typecheck
npm run build
```

## Tauri shell (dev)

```sh
cd src-tauri
cargo tauri dev      # boots the backend sidecar + webview
cargo test
cargo clippy -- -D warnings
```

## Tests and gates

```sh
cd backend
../.venv/bin/pytest -q
../.venv/bin/ruff check .
../.venv/bin/black --check .
../.venv/bin/mypy catfinder
```

Vite and Tauri dev tasks are above; packaging is documented in `docs/packaging.md`.
