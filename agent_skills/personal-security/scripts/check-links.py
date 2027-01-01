#!/usr/bin/env python3
"""Check local Markdown links and path-like backticked paths.

External URLs and anchors are ignored. Markdown links are resolved relative to
the source file, with root-relative links resolved from the repository root.
Backticked values that look like local paths are checked the same way.
"""
import re
import sys
from pathlib import Path

from workspace_path import ROOT, SCAN_SKIP_DIRS

LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)(?:\\#[^)]*)?\)")
BACKTICK = re.compile(r"`([^`\n]+)`")
PATH_SUFFIXES = {".md", ".py", ".json", ".yml", ".yaml", ".txt"}


def is_external(target: str) -> bool:
    return target.startswith(("http://", "https://", "mailto:", "//", "#"))


def is_placeholder(target: str) -> bool:
    return any(token in target for token in ("<", ">", "...", "*", "xxx"))


def is_generated_artifact(path: Path) -> bool:
    relative = path.relative_to(ROOT)
    return any(part.lower().startswith("diagram") for part in relative.parts)


def local_targets(text: str) -> list[str]:
    targets = [match.group(1) for match in LINK.finditer(text)]
    for match in BACKTICK.finditer(text):
        value = match.group(1).strip()
        if (
            is_external(value)
            or is_placeholder(value)
            or value.startswith(("$", "~"))
            or any(ch.isspace() for ch in value)
        ):
            continue
        suffix = Path(value.split("#", 1)[0]).suffix.lower()
        if value.startswith(("./", "../", "/")) or ("/" in value and suffix in PATH_SUFFIXES) or suffix == ".md":
            targets.append(value)
    return targets


def target_exists(source: Path, target: str) -> bool:
    clean = target.split("#", 1)[0].strip()
    if not clean:
        return True
    if clean.startswith("/"):
        return (ROOT / clean.lstrip("/")).exists()
    return (source.parent / clean).exists() or (ROOT / clean).exists()


def main() -> int:
    missing = []
    for path in sorted(ROOT.rglob("*.md")):
        if set(path.relative_to(ROOT).parts) & SCAN_SKIP_DIRS or is_generated_artifact(path):
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        for target in local_targets(text):
            if is_external(target) or is_placeholder(target):
                continue
            if not target_exists(path, target):
                missing.append((str(path.relative_to(ROOT)), target))

    if missing:
        print("check-links: MISSING", file=sys.stderr)
        for source, target in missing:
            print(f"- {source} -> {target}", file=sys.stderr)
        return 1

    print("check-links: OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
