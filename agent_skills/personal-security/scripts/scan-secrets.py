#!/usr/bin/env python3
"""High-signal secret scan for staged, tracked, or passed files.

Usage:
  python3 scripts/scan-secrets.py [FILE ...]
  python3 scripts/scan-secrets.py --staged

Without paths, scans git staged files when present, otherwise tracked files,
or all non-private repository files outside git. This is a guardrail, not a
replacement for a full secret scanner.
"""
import re
import subprocess
import sys
from pathlib import Path

from workspace_path import ROOT, SCAN_SKIP_DIRS

BINARY_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".pdf", ".zip"}

PATTERNS = [
    ("private-key", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |PGP )?PRIVATE KEY-----")),
    ("aws-key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("github-token", re.compile(r"\b(?:ghp|gho|ghs|ghu|ghr)_[A-Za-z0-9]{36,}\b")),
    ("slack-token", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}\b")),
    ("google-api-key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    (
        "secret-assignment",
        re.compile(
            r"(?i)\b(?:password|passwd|secret|token|api[_-]?key)\b\s*[:=]\s*['\"][^'\"]{12,}['\"]"
        ),
    ),
]


def luhn(digits: str) -> bool:
    if not 13 <= len(digits) <= 19:
        return False
    total = 0
    for index, char in enumerate(reversed(digits)):
        value = int(char)
        if index % 2 == 1:
            value *= 2
            if value > 9:
                value -= 9
        total += value
    return total % 10 == 0


def card_candidates(text: str) -> list[tuple[int, int, str]]:
    hits = []
    for match in re.finditer(r"\b(?:\d[ -]?){12,18}\d\b", text):
        digits = re.sub(r"\D", "", match.group(0))
        if luhn(digits):
            hits.append((match.start(), match.end(), match.group(0)))
    return hits


def git_files(args: list[str]) -> list[Path]:
    out = subprocess.check_output(
        ["git", *args],
        cwd=ROOT,
        text=True,
        stderr=subprocess.DEVNULL,
    )
    return [ROOT / line for line in out.splitlines() if line]


def staged_files() -> list[Path]:
    try:
        return git_files(["diff", "--cached", "--name-only", "--diff-filter=ACM"])
    except (subprocess.CalledProcessError, FileNotFoundError):
        return []


def repository_files() -> list[Path]:
    try:
        tracked = git_files(["ls-files"])
        if tracked:
            return tracked
    except (subprocess.CalledProcessError, FileNotFoundError):
        pass
    return [
        path
        for path in sorted(ROOT.rglob("*"))
        if path.is_file() and not (set(path.relative_to(ROOT).parts) & SCAN_SKIP_DIRS)
    ]


def display(path: Path) -> str:
    try:
        return str(path.relative_to(ROOT))
    except ValueError:
        return str(path)


def main() -> int:
    args = sys.argv[1:]
    if "--staged" in args:
        files = staged_files()
    elif args:
        files = [Path(value) for value in args]
    else:
        files = staged_files() or repository_files()

    findings = 0
    for path in files:
        if not path.is_file() or path.suffix.lower() in BINARY_SUFFIXES:
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        name = display(path)
        for label, pattern in PATTERNS:
            for match in pattern.finditer(text):
                line = text.count("\n", 0, match.start()) + 1
                print(f"{name}:{line}:{label}: potential secret")
                findings += 1
        for start, end, value in card_candidates(text):
            line = text.count("\n", 0, start) + 1
            digits = len(re.sub(r"\D", "", value))
            print(f"{name}:{line}:card-number: possible card number ({digits} digits)")
            findings += 1

    if findings:
        print("scan-secrets: findings present; review before committing", file=sys.stderr)
        return 1
    print("scan-secrets: OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
