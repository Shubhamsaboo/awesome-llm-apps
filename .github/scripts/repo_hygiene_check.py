#!/usr/bin/env python3
"""Repository hygiene check for awesome-llm-apps.

Runs offline using the Python standard library only. Verifies:
1. Zero broken relative/local links in root README.md.
2. Zero forbidden EOL/renamed packages in tracked requirements files
   (google-generativeai, duckduckgo-search, duckduckgo_search).
3. Zero committed build artifacts or OS junk in tracked files
   (web/build/, .DS_Store, *.js.map).
4. Valid project paths immediately after cloning this repository in READMEs.

Paths tracked in the git index but already deleted in the working tree are
skipped so the check passes both before and after staging deletions.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import unquote

FORBIDDEN_PACKAGES = {
    "google-generativeai",
    "google_generativeai",
    "duckduckgo-search",
    "duckduckgo_search",
}

EXTERNAL_SCHEME_RE = re.compile(
    r"^(?:https?:|mailto:|tel:|data:|javascript:|//)",
    re.IGNORECASE,
)
FENCED_CODE_RE = re.compile(r"```.*?```", re.DOTALL)
MD_INLINE_LINK_RE = re.compile(r"!?\[[^\]]*\]\(([^)]+)\)")
MD_REF_DEF_RE = re.compile(r"^\s*\[[^\]]+\]:\s*(\S+)", re.MULTILINE)
HTML_ATTR_LINK_RE = re.compile(r"""(?:href|src)\s*=\s*["']([^"']+)["']""", re.IGNORECASE)
REQ_NAME_RE = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._-]*)")


def get_repo_root() -> Path:
    try:
        out = subprocess.check_output(
            ["git", "rev-parse", "--show-toplevel"],
            text=True,
            stderr=subprocess.PIPE,
        ).strip()
        if out:
            return Path(out)
    except (subprocess.CalledProcessError, FileNotFoundError):
        pass
    return Path(__file__).resolve().parents[2]


def get_tracked_existing_files(repo_root: Path) -> list[str]:
    out = subprocess.check_output(
        ["git", "ls-files"],
        cwd=str(repo_root),
        text=True,
    )
    return [
        rel_path
        for rel_path in out.splitlines()
        if rel_path and (repo_root / rel_path).exists()
    ]


def check_readme_local_links(repo_root: Path) -> tuple[int, list[str]]:
    readme_path = repo_root / "README.md"
    if not readme_path.is_file():
        return 0, ["README.md is missing at repository root"]

    text = readme_path.read_text(encoding="utf-8")
    cleaned = FENCED_CODE_RE.sub("", text)

    raw_targets: list[str] = []
    raw_targets.extend(MD_INLINE_LINK_RE.findall(cleaned))
    raw_targets.extend(MD_REF_DEF_RE.findall(cleaned))
    raw_targets.extend(HTML_ATTR_LINK_RE.findall(cleaned))

    checked = 0
    errors: list[str] = []

    for raw in raw_targets:
        target = raw.strip()
        if target.startswith("<") and ">" in target:
            target = target[1 : target.index(">")].strip()
        else:
            parts = target.split()
            target = parts[0] if parts else ""

        if not target or target.startswith("#"):
            continue
        if EXTERNAL_SCHEME_RE.match(target):
            continue

        path_part = unquote(target.split("#", 1)[0].split("?", 1)[0]).strip()
        if not path_part:
            continue

        checked += 1
        candidate = (
            repo_root / path_part.lstrip("/")
            if path_part.startswith("/")
            else repo_root / path_part
        )
        if not candidate.exists():
            errors.append(f"README.md broken local link: {raw!r} -> {path_part}")

    return checked, errors


# Check literal commands only. Never execute instructions from a README.
CLONE_CD_RE = re.compile(
    r"^[ \t]*git clone (?:--depth[ =]\d+ )?https://github\.com/Shubhamsaboo/awesome-llm-apps(?:\.git)?[ \t]*\n"
    r"\s*cd[ \t]+(?:\./)?([\w./-]+)[ \t]*$",
    re.IGNORECASE | re.MULTILINE,
)


def check_clone_paths(repo_root: Path, tracked_files: list[str]) -> tuple[int, list[str]]:
    errors = []
    checked = 0
    for path in tracked_files:
        if Path(path).name.lower() != "readme.md":
            continue
        text = (repo_root / path).read_text(encoding="utf-8")
        for match in CLONE_CD_RE.finditer(text):
            checked += 1
            target = Path(match.group(1))
            if (target.parts[:1] != ("awesome-llm-apps",) or ".." in target.parts
                    or not repo_root.joinpath(*target.parts[1:]).is_dir()):
                line = text.count("\n", 0, match.start(1)) + 1
                errors.append(f"{path}:{line}: invalid path after git clone: {target}")
    return checked, errors


def check_forbidden_requirements(
    repo_root: Path, tracked_files: list[str]
) -> tuple[int, list[str]]:
    req_files = [
        p
        for p in tracked_files
        if "requirements" in os.path.basename(p).lower() and p.endswith(".txt")
    ]
    errors: list[str] = []

    for rel_path in req_files:
        full_path = repo_root / rel_path
        if not full_path.is_file():
            continue
        try:
            lines = full_path.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError as exc:
            errors.append(f"{rel_path}: failed to read ({exc})")
            continue

        for lineno, raw_line in enumerate(lines, start=1):
            line = raw_line.split("#", 1)[0].strip()
            if not line or line.startswith("-"):
                continue
            match = REQ_NAME_RE.match(line)
            if not match:
                continue
            pkg_name = match.group(1).lower()
            if pkg_name in FORBIDDEN_PACKAGES:
                errors.append(
                    f"{rel_path}:{lineno}: forbidden package '{pkg_name}' ({line})"
                )

    return len(req_files), errors


def check_forbidden_artifacts(tracked_files: list[str]) -> tuple[int, list[str]]:
    errors: list[str] = []
    for rel_path in tracked_files:
        norm = rel_path.replace("\\", "/")
        basename = os.path.basename(norm)
        if norm.startswith("web/build/") or "/web/build/" in norm:
            errors.append(f"committed build artifact (web/build/): {norm}")
        elif basename == ".DS_Store":
            errors.append(f"committed OS junk (.DS_Store): {norm}")
        elif norm.endswith(".js.map"):
            errors.append(f"committed sourcemap (*.js.map): {norm}")
    return len(tracked_files), errors


def main() -> int:
    repo_root = get_repo_root()
    tracked_files = get_tracked_existing_files(repo_root)

    links_checked, link_errors = check_readme_local_links(repo_root)
    clones_checked, clone_errors = check_clone_paths(repo_root, tracked_files)
    req_checked, req_errors = check_forbidden_requirements(repo_root, tracked_files)
    files_checked, artifact_errors = check_forbidden_artifacts(tracked_files)

    print(f"[repo-hygiene] README.md local links checked: {links_checked} (errors: {len(link_errors)})")
    print(f"[repo-hygiene] Tracked requirements files checked: {req_checked} (errors: {len(req_errors)})")
    print(f"[repo-hygiene] Tracked files scanned for artifacts: {files_checked} (errors: {len(artifact_errors)})")

    print(f"[repo-hygiene] Post-clone paths checked: {clones_checked} (errors: {len(clone_errors)})")

    all_errors = link_errors + req_errors + artifact_errors + clone_errors
    if all_errors:
        print("\nRepository hygiene check FAILED:", file=sys.stderr)
        for err in all_errors:
            print(f"  - {err}", file=sys.stderr)
        return 1

    print("[repo-hygiene] OK: all repository hygiene checks passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
