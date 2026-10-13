#!/usr/bin/env bash
# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

# Prohibited-terminology gate (SPEC §17 AI-silence + no-emoji policy).
set -euo pipefail

cd "$(dirname "$0")/../.."
PYTHON="${PYTHON:-./.venv/bin/python}"
if [ ! -x "$PYTHON" ]; then
  PYTHON="python3"
fi
exec "$PYTHON" frontend/scripts/check_terminology.py
