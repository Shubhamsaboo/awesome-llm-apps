#!/usr/bin/env python3
"""Resolve the private data directory for personal-security runtime data.

Resolution order:
1. an explicit CLI value;
2. the PERSONAL_SECURITY_HOME environment variable;
3. ~/.personal-security (portable across Linux, macOS, and Windows).

The data directory must live outside the public skill repository. Keeping it
outside the repo means someone with access to the skill checkout cannot read
private notes, reports, or evidence merely because ignore rules are ineffective.
"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENV_VAR = "PERSONAL_SECURITY_HOME"
DEFAULT_DIR_NAME = ".personal-security"
FORBIDDEN_RUNTIME_DIRS = ("workspace", "reports", "evidence", "private", DEFAULT_DIR_NAME)
SCAN_SKIP_DIRS = frozenset(
    {".git", ".cache", "__pycache__", "node_modules", "video", *FORBIDDEN_RUNTIME_DIRS}
)


def default_workspace() -> Path:
    return Path.home() / DEFAULT_DIR_NAME


def is_inside_repo(path: Path, root: Path = ROOT) -> bool:
    candidate = path.expanduser().resolve()
    base = root.expanduser().resolve()
    return candidate == base or base in candidate.parents


def resolve_workspace(
    explicit: str | None = None,
    *,
    root: Path = ROOT,
    allow_repo: bool = False,
) -> Path:
    raw = explicit if explicit not in (None, "") else os.environ.get(ENV_VAR, "")
    path = Path(raw).expanduser() if raw else default_workspace()
    if not path.is_absolute():
        path = Path.cwd() / path
    path = path.resolve()
    if not allow_repo and is_inside_repo(path, root):
        raise ValueError(
            f"private data directory must be outside the public skill repository: {path}"
        )
    return path


def main() -> int:
    try:
        path = resolve_workspace(sys.argv[1] if len(sys.argv) > 1 else None)
    except ValueError as exc:
        print(f"workspace-path: {exc}", file=sys.stderr)
        return 2
    print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
