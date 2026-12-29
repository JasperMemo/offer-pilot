#!/usr/bin/env python3
"""Pre-commit privacy and local-path scanner for OfferPilot.

Scans every git-tracked file (or staged files) using Python stdlib only.
Exits with code 1 if potential personal data, credentials, or hardcoded
personal filesystem paths are detected.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parent.parent
SELF_REL = "scripts/privacy_guard.py"

PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("cn_phone", re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")),
    ("win_abs_path", re.compile(r"[A-Za-z]:\\(?:Users|AgentProject|Offer|Codex-Projects|Jasper)[^\s\"'`)]*", re.I)),
    ("win_slash_path", re.compile(r"[A-Za-z]:/(?:Users|AgentProject|Offer|Codex-Projects|Jasper)[^\s\"'`)]*", re.I)),
    ("private_vault_name", re.compile(r"Jasper个人知识库|Offer管家")),
    ("github_token", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b")),
    ("generic_secret", re.compile(r"(?i)(?:cookie|api[_-]?key|access[_-]?token|password)\s*[:=]\s*[\"'][^\"'\s]{16,}[\"']")),
]

# Files ignored by default (binary or scanner itself where pattern literals live)
SKIP_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".woff", ".woff2", ".zip"}


def list_tracked_files(staged_only: bool) -> list[str]:
    cmd = ["git", "diff", "--cached", "--name-only", "--diff-filter=ACM"] if staged_only else ["git", "ls-files"]
    proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, encoding="utf-8", check=True)
    return [line.strip() for line in proc.stdout.splitlines() if line.strip()]


def scan(staged_only: bool) -> int:
    files = list_tracked_files(staged_only)
    hits: list[tuple[str, int, str, str]] = []
    for rel in files:
        if rel == SELF_REL or Path(rel).suffix.lower() in SKIP_SUFFIXES:
            continue
        path = ROOT / rel
        if not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        for lineno, line in enumerate(text.splitlines(), 1):
            for label, regex in PATTERNS:
                if regex.search(line):
                    hits.append((rel, lineno, label, line.strip()[:120]))
    if hits:
        print(f"[privacy_guard] BLOCKED: found {len(hits)} potential sensitive hit(s):", file=sys.stderr)
        for rel, lineno, label, snippet in hits:
            print(f"  - {rel}:{lineno} [{label}] {snippet}", file=sys.stderr)
        return 1
    print(f"[privacy_guard] OK: scanned {len(files)} file(s), 0 hit(s).")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Scan OfferPilot tracked files for privacy leaks.")
    parser.add_argument("--staged", action="store_true", help="Scan only git-staged files.")
    args = parser.parse_args()
    return scan(staged_only=args.staged)


if __name__ == "__main__":
    raise SystemExit(main())
