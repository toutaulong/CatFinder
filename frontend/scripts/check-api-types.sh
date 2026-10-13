#!/usr/bin/env bash
# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

# Non-mutating frontend types drift gate (SPEC §13 / I6-OPENAPI-02).
# Regenerates api.ts into a temp file and diffs against the committed file.
set -euo pipefail

cd "$(dirname "$0")/.."
tmp="$(mktemp)"
trap 'rm -f "$tmp"' EXIT

openapi-typescript ../backend/openapi.json -o "$tmp"
if ! diff -u src/types/api.ts "$tmp"; then
  echo "types drift detected: regenerate with 'npm run gen:types'" >&2
  exit 1
fi
echo "types drift gate OK"
