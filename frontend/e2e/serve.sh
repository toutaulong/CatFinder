#!/usr/bin/env bash
# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

# Isolated backend + Vite for the Playwright suite.
# Starts the backend with a fresh runtime dir and an isolated working directory,
# waits for its readiness handshake (port.json), then runs Vite in the foreground
# against that same runtime dir so the frontend resolves the real authority/token.
#
# The backend runs with cwd=$RUNTIME_DIR so its relative sqlite task.db and
# output_root land inside the temp dir (never in frontend/, where Vite would
# watch the file and reload the page, dropping the in-memory first-run state).
set -euo pipefail

RUNTIME_DIR="$(mktemp -d "${TMPDIR:-/tmp}/catfinder-e2e-XXXXXX")"
export CATFINDER_RUNTIME_DIR="$RUNTIME_DIR"

REPO_ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
PYTHON="${CATFINDER_PYTHON:-$REPO_ROOT/.venv/bin/python}"

BACKEND_PID=""
VITE_PID=""

cleanup() {
  if [ -n "$VITE_PID" ]; then kill "$VITE_PID" 2>/dev/null || true; fi
  if [ -n "$BACKEND_PID" ]; then kill "$BACKEND_PID" 2>/dev/null || true; fi
  rm -rf "$RUNTIME_DIR" 2>/dev/null || true
}
trap cleanup EXIT INT TERM

# Run the backend from the temp dir with the repo's backend on PYTHONPATH so the
# catfinder package resolves regardless of editable-install state.
(
  cd "$RUNTIME_DIR"
  PYTHONPATH="$REPO_ROOT/backend${PYTHONPATH:+:$PYTHONPATH}" "$PYTHON" -m catfinder.main
) &
BACKEND_PID=$!

# Wait for the backend readiness handshake.
ready=0
for _ in $(seq 1 200); do
  if [ -f "$RUNTIME_DIR/port.json" ]; then ready=1; break; fi
  sleep 0.1
done
if [ "$ready" -ne 1 ]; then
  echo "backend did not publish port.json within 20s" >&2
  exit 1
fi

cd "$REPO_ROOT/frontend"
npm run dev &
VITE_PID=$!

wait "$VITE_PID"
