# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""Prohibited-terminology gate (SPEC §17 AI-silence + no-emoji policy).

Scans source files for artificial-intelligence terminology, emoji and
AI-authored markers. Exits non-zero when a violation is found so it can run
as a CI gate (frontend `npm run check:terminology`).

Run: python frontend/scripts/check_terminology.py
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]

_SCAN_DIRS = [
    _REPO_ROOT / "frontend" / "src",
    _REPO_ROOT / "backend" / "catfinder",
    _REPO_ROOT / "backend" / "scripts",
    _REPO_ROOT / "backend" / "tests",
]

_SOURCE_SUFFIXES = {".py", ".ts", ".tsx", ".js", ".jsx", ".rs", ".toml", ".json", ".yml", ".yaml"}

# Standalone "AI"/"LLM"/"GPT" plus specific model/provider product names.
_AI_TERMS = re.compile(
    r"\bai\b|\bllms?\b|\bgpt\b|chatgpt|copilot|\bclaude\b|\bopenai\b|\banthropic\b"
    r"|\bgemini\b"
    r"|artificial intelligence|machine learning|deep learning|neural network"
    r"|large language model|foundation model|generative ai|agentic",
    re.IGNORECASE,
)

# AI-authored comment markers banned from diffs (SPEC §17).
_AUTHORED_MARKERS = re.compile(r"as requested|per your|\bprompt\b", re.IGNORECASE)

# Emoji and pictograph ranges (excluding simple check/cross marks).
_EMOJI = re.compile(
    "[\U0001F000-\U0001FAFF\U00002600-\U000027BF\U0001F1E6-\U0001F1FF\U0000FE00-\U0000FE0F]"
)

# Emoji the owner explicitly approved for UI affordances; stripped before the
# no-emoji check. (U+1F4C1 "open file folder" is the folder-open shortcut.)
_ALLOWED_EMOJI = frozenset({"\U0001F4C1"})


def _scan() -> list[str]:
    violations: list[str] = []
    for directory in _SCAN_DIRS:
        if not directory.exists():
            continue
        for path in sorted(directory.rglob("*")):
            if not path.is_file() or path.suffix not in _SOURCE_SUFFIXES:
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            for line_no, line in enumerate(text.splitlines(), 1):
                if _AI_TERMS.search(line):
                    violations.append(f"{path}:{line_no}: AI terminology: {line.strip()[:100]}")
                emoji_line = line
                for allowed in _ALLOWED_EMOJI:
                    emoji_line = emoji_line.replace(allowed, "")
                if _EMOJI.search(emoji_line):
                    violations.append(f"{path}:{line_no}: emoji: {line.strip()[:100]}")
                # Authored markers are only meaningful inside comments/docstrings.
                if _AUTHORED_MARKERS.search(line) and _in_comment_or_docstring(path, line):
                    violations.append(
                        f"{path}:{line_no}: AI-authored marker: {line.strip()[:100]}"
                    )
    return violations


def _in_comment_or_docstring(path: Path, line: str) -> bool:
    stripped = line.lstrip()
    if path.suffix == ".py":
        return stripped.startswith(("#", '"""', "'''")) or " # " in line
    if path.suffix in {".ts", ".tsx", ".js", ".jsx"}:
        return stripped.startswith(("//", "/*", "*")) or "// " in line
    if path.suffix == ".rs":
        return stripped.startswith(("//", "/*", "*"))
    return False


def main() -> int:
    violations = _scan()
    if violations:
        for violation in violations:
            print(violation, file=sys.stderr)
        print(f"prohibited terminology: {len(violations)} violation(s)", file=sys.stderr)
        return 1
    print("terminology gate OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
