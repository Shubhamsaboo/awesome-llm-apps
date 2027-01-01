#!/usr/bin/env python3
"""Create and seed the private personal-security data directory.

The directory is outside the skill repository and is created with private
permissions. Existing files are never overwritten; use --force to replace
seeded templates only when explicitly requested.
"""
import argparse
import os
import shutil
import sys
from pathlib import Path

from workspace_path import ROOT, resolve_workspace

# template name -> (subdirectory or "", target filename)
SEED_FILES = {
    "asset-register.md": ("", "asset-register.md"),
    "asset-note.md": ("notes", "asset-note.md"),
    "session-notes.md": ("notes", "session-notes.md"),
    "official-contacts.md": ("notes", "official-contacts.md"),
    "evidence-packet.md": ("notes", "evidence-packet.md"),
    "needs-user.md": ("", "needs-user.md"),
}
DIRS = ("reviews", "reports", "evidence", "work", "tmp", "assets", "notes")


def create_workspace(path: Path, *, force: bool = False) -> list[str]:
    os.umask(0o077)
    path.mkdir(parents=True, exist_ok=True)
    path.chmod(0o700)
    created: list[str] = []
    for directory in DIRS:
        target = path / directory
        target.mkdir(mode=0o700, exist_ok=True)
        target.chmod(0o700)
    for source_name, (subdir, target_name) in SEED_FILES.items():
        source = ROOT / "templates" / source_name
        target = path / subdir / target_name if subdir else path / target_name
        if not source.is_file():
            raise FileNotFoundError(f"missing template: {source}")
        if target.exists() and not force:
            continue
        target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        target.chmod(0o600)
        created.append(str(target.relative_to(path)))
    ledger = path / "check-results.jsonl"
    if not ledger.exists():
        ledger.touch(mode=0o600)
        ledger.chmod(0o600)
        created.append("check-results.jsonl")
    return created


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", help="override the private data directory")
    parser.add_argument("--force", action="store_true", help="overwrite seeded template files")
    args = parser.parse_args()
    try:
        workspace = resolve_workspace(args.workspace)
    except ValueError as exc:
        print(f"init-workspace: {exc}", file=sys.stderr)
        return 2
    try:
        created = create_workspace(workspace, force=args.force)
    except OSError as exc:
        print(f"init-workspace: failed: {exc}", file=sys.stderr)
        return 1
    print(f"workspace: {workspace}")
    if created:
        print("created: " + ", ".join(created))
    else:
        print("already initialized; no files overwritten")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
