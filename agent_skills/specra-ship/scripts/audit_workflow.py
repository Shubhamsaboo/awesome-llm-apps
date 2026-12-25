#!/usr/bin/env python3
"""Deterministic workflow gate for Specra-Ship: plan, scope, and pre-ship checks."""

from __future__ import annotations

import argparse
import fnmatch
import json
import math
import os
import re
import shlex
import subprocess
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

REQUIRED_SECTIONS = (
    "Objective",
    "Target Files",
    "Tasks",
    "Verification",
    "Acceptance Criteria",
)

PLACEHOLDER_PATTERNS = (
    ("TODO", re.compile(r"\bTODO\b", re.IGNORECASE)),
    ("TBD", re.compile(r"\bTBD\b", re.IGNORECASE)),
    ("FIXME", re.compile(r"\bFIXME\b", re.IGNORECASE)),
    ("implement logic here", re.compile(r"implement logic here", re.IGNORECASE)),
    ("...", re.compile(r"\.\.\.")),
)

SECRET_PATTERNS = (
    ("AWS Access Key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("GitHub Token", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9_]{20,}|github_pat_[A-Za-z0-9_]{20,})\b")),
    ("OpenAI API Key", re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_-]{20,}\b")),
    ("Slack Token", re.compile(r"\bxoxb-[0-9A-Za-z-]{10,}\b")),
    ("Google API Key", re.compile(r"\bAIza[0-9A-Za-z\-_]{35}\b")),
    ("Private Key Header", re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP )?PRIVATE KEY-----")),
    ("Bearer Token", re.compile(r"\bBearer\s+[A-Za-z0-9\-._~+/]{20,}=*")),
)

CREDENTIAL_ASSIGN_RE = re.compile(
    r"""(?i)\b[a-z0-9_]*(?:api_key|secret|token|password|passwd|private_key|client_secret|auth)[a-z0-9_]*\s*[:=]\s*['"]([^'"]{20,})['"]"""
)
MIN_ENTROPY_LEN = 20
MIN_ENTROPY_THRESHOLD = 3.8

ALLOWED_ENV_NAMES = {".env.example", ".env.sample", ".env.template"}
ALLOW_SECRET_RE = re.compile(r"(?:#|//).*(?:audit:\s*allow-secret|specra:ignore-secret)\b")
UUID_RE = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
GIT_SHA_RE = re.compile(r"^[0-9a-fA-F]{40}$")
INTEGRITY_RE = re.compile(r"(?i)(?:sha(?:256|384|512)[:\-]|\b(?:integrity|checksum)\s*[:=])")
PLACEHOLDER_SECRET_WORDS = ("example", "changeme", "placeholder", "dummy", "your_api_key_here", "replace_me")
HOOK_START = "# >>> SPECRA-PRE-COMMIT-START >>>"
HOOK_END = "# <<< SPECRA-PRE-COMMIT-END <<<"

DEFAULT_CONFIG: dict[str, object] = {
    "protected_paths": [
        ".github/workflows/**",
        "migrations/**",
        "Dockerfile*",
        "docker-compose*.yml",
        "package-lock.json",
        "poetry.lock",
    ],
    "secret_allowlist_paths": [],
    "secret_allowlist_patterns": [],
    "max_deleted_lines": 300,
    "verify_cmd": "",
    "verify_timeout": 120,
}

ALWAYS_DEBUG_PATTERNS = (
    ("debugger", re.compile(r"\bdebugger\b")),
    ("TODO", re.compile(r"\bTODO\b")),
    ("FIXME", re.compile(r"\bFIXME\b")),
    ("XXX", re.compile(r"\bXXX\b")),
    ("HACK", re.compile(r"\bHACK\b")),
)

PROD_ONLY_DEBUG_PATTERNS = (
    ("print(", re.compile(r"\bprint\s*\(")),
    ("console.log(", re.compile(r"\bconsole\.log\s*\(")),
)


@dataclass
class CheckResult:
    """Structured outcome for a single audit check."""

    name: str
    ok: bool
    summary: str
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    suppressed_secrets: int = 0


def normalize_path(path_str: str) -> str:
    """Normalize a file path to forward slashes without leading './'."""
    cleaned = path_str.strip()
    if len(cleaned) >= 2 and cleaned[0] == '"' and cleaned[-1] == '"':
        cleaned = cleaned[1:-1]
    cleaned = cleaned.replace("\\", "/")
    while cleaned.startswith("./"):
        cleaned = cleaned[2:]
    return cleaned


def parse_diff_header_path(raw_target: str) -> str:
    """Extract normalized file path from a unified diff '+++ ...' header."""
    target = raw_target.split("\t", 1)[0].strip()
    if len(target) >= 2 and target[0] == '"' and target[-1] == '"':
        target = target[1:-1]
    if target.startswith("b/"):
        target = target[2:]
    return normalize_path(target)


def get_git_root() -> Path | None:
    """Return the Git repository root directory, or None outside a git repo."""
    res = run_git(["rev-parse", "--show-toplevel"])
    if res.returncode != 0 or not res.stdout.strip():
        return None
    return Path(res.stdout.strip())


def is_test_file(path_str: str) -> bool:
    """Return True if path_str looks like an automated test file."""
    norm = normalize_path(path_str)
    parts = norm.split("/")
    filename = parts[-1] if parts else ""
    if "tests" in parts[:-1] or "__tests__" in parts[:-1]:
        return True
    return bool(re.match(r"^(?:test_.*|.*_test|.*\.test|.*\.spec)\.[^.]+$", filename))


def is_blocked_env_file(path_str: str) -> bool:
    """Return True if path_str is a .env file other than safe template files."""
    name = normalize_path(path_str).split("/")[-1]
    if name == ".env":
        return True
    return name.startswith(".env.") and name not in ALLOWED_ENV_NAMES


def shannon_entropy(value: str) -> float:
    """Compute Shannon entropy in bits per character."""
    if not value:
        return 0.0
    counts = Counter(value)
    length = len(value)
    return -sum((c / length) * math.log2(c / length) for c in counts.values())


def is_false_positive_secret(value: str, line: str) -> bool:
    """Return True if value/line is a hash, UUID, git SHA, or explicit placeholder."""
    if INTEGRITY_RE.search(line) or INTEGRITY_RE.search(value):
        return True
    if GIT_SHA_RE.match(value) or UUID_RE.match(value):
        return True
    lowered = value.lower()
    if any(word in lowered for word in PLACEHOLDER_SECRET_WORDS):
        return True
    if len(set(value)) <= 2 or re.search(r"(.)\1{7,}", value):
        return True
    return False


def resolve_plan_path(explicit: Path | None) -> Path:
    """Resolve explicit --plan path, ./PLAN.md, <repo_root>/PLAN.md, or <repo_root>/.specra/PLAN.md."""
    if explicit is not None:
        return explicit
    cwd_plan = Path("PLAN.md")
    if cwd_plan.is_file():
        return cwd_plan
    cwd_specra = Path(".specra") / "PLAN.md"
    if cwd_specra.is_file():
        return cwd_specra
    root = get_git_root()
    if root is not None:
        root_plan = root / "PLAN.md"
        if root_plan.is_file():
            return root_plan
        return root / ".specra" / "PLAN.md"
    return cwd_specra


def matches_target(changed_file: str, target_pattern: str) -> bool:
    """Match changed_file against an exact path, directory prefix, or glob."""
    if target_pattern.endswith("/"):
        return changed_file.startswith(target_pattern)
    if any(ch in target_pattern for ch in "*?["):
        return fnmatch.fnmatch(changed_file, target_pattern)
    return changed_file == target_pattern


def run_git(args: list[str]) -> subprocess.CompletedProcess[str]:
    """Run a git command with unquoted UTF-8 paths and capture output without raising."""
    return subprocess.run(
        ["git", "-c", "core.quotepath=false", *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )


def detect_verify_cmd(base_dir: Path | None = None) -> str:
    """Auto-detect project stack to suggest a sensible default verify_cmd."""
    root = base_dir if base_dir is not None else Path(".")
    if any((root / f).is_file() for f in ("pyproject.toml", "requirements.txt", "pytest.ini")):
        return "pytest"
    if (root / "package.json").is_file():
        return "npm test"
    if (root / "go.mod").is_file():
        return "go test ./..."
    if (root / "Cargo.toml").is_file():
        return "cargo test"
    return ""


def load_config(config_path: Path | None) -> tuple[dict[str, object] | None, str | None]:
    """Load .specra/config.json (or explicit --config) merged with DEFAULT_CONFIG."""
    if config_path is not None:
        target = config_path
    else:
        cwd_cfg = Path(".specra") / "config.json"
        root = get_git_root()
        target = cwd_cfg if cwd_cfg.is_file() or root is None else (root / ".specra" / "config.json")
    if not target.is_file():
        if config_path is not None:
            return None, f"Config file not found: {config_path}"
        return dict(DEFAULT_CONFIG), None

    try:
        raw = json.loads(target.read_text(encoding="utf-8", errors="replace"))
    except json.JSONDecodeError as exc:
        return None, f"Malformed JSON in config '{target}': {exc}"
    if not isinstance(raw, dict):
        return None, f"Config '{target}' must be a JSON object."

    merged = dict(DEFAULT_CONFIG)
    merged.update(raw)
    return merged, None


def get_deleted_line_stats() -> tuple[int, list[tuple[str, int]]]:
    """Return (total_deleted_lines, sorted [(file, deleted)]) from staged + unstaged numstat."""
    if run_git(["rev-parse", "--is-inside-work-tree"]).returncode != 0:
        return 0, []
    per_file: dict[str, int] = {}
    for cmd in (["diff", "--numstat"], ["diff", "--cached", "--numstat"]):
        res = run_git(cmd)
        if res.returncode != 0:
            continue
        for line in res.stdout.splitlines():
            parts = line.split("\t")
            if len(parts) >= 3 and parts[1].isdigit():
                path = normalize_path(parts[2])
                per_file[path] = per_file.get(path, 0) + int(parts[1])
    ranked = sorted(per_file.items(), key=lambda kv: kv[1], reverse=True)
    return sum(per_file.values()), ranked


def evaluate_plan(plan_path: Path) -> CheckResult:
    """Validate plan existence, required sections, and absence of placeholders."""
    if not plan_path.is_file():
        return CheckResult("plan", False, "", errors=[f"Plan file not found: {plan_path}"])

    content = plan_path.read_text(encoding="utf-8", errors="replace")
    if not content.strip():
        return CheckResult("plan", False, "", errors=[f"Plan file is empty: {plan_path}"])

    lines = content.splitlines()
    found_sections: set[str] = set()
    for line in lines:
        heading_match = re.match(r"^\s*#{1,6}\s+(.+?)\s*$", line)
        if heading_match:
            heading = heading_match.group(1).strip().lower()
            for req in REQUIRED_SECTIONS:
                if req.lower() == heading or heading.startswith(req.lower()):
                    found_sections.add(req)

    errors = [f"Missing required section: '{req}'" for req in REQUIRED_SECTIONS if req not in found_sections]
    for idx, line in enumerate(lines, start=1):
        for label, pattern in PLACEHOLDER_PATTERNS:
            if pattern.search(line):
                errors.append(f"Line {idx}: Found placeholder '{label}'")

    if errors:
        return CheckResult("plan", False, "", errors=errors)
    return CheckResult("plan", True, f"OK: Plan '{plan_path}' passed validation.")


def extract_target_files(plan_path: Path) -> set[str]:
    """Extract normalized file paths, globs, or directory prefixes from Target Files."""
    lines = plan_path.read_text(encoding="utf-8", errors="replace").splitlines()
    in_section = False
    targets: set[str] = set()

    for line in lines:
        heading_match = re.match(r"^\s*#{1,6}\s+(.+?)\s*$", line)
        if heading_match:
            title = heading_match.group(1).strip().lower()
            if in_section:
                break
            if title == "target files" or title.startswith("target files"):
                in_section = True
            continue

        if not in_section or not line.strip():
            continue

        backticked = re.findall(r"`([^`]+)`", line)
        if backticked:
            targets.add(normalize_path(backticked[0]))
            continue

        stripped = re.sub(r"^\s*(?:[-*]|\d+\.)\s*", "", line).strip()
        if stripped:
            targets.add(normalize_path(stripped.split()[0]))

    return targets


def get_git_changed_files() -> list[str] | None:
    """Return modified, staged, and untracked files from git, or None if outside git."""
    if run_git(["rev-parse", "--is-inside-work-tree"]).returncode != 0:
        return None

    files: set[str] = set()
    for cmd in (["diff", "--name-only"], ["diff", "--cached", "--name-only"]):
        res = run_git(cmd)
        if res.returncode != 0:
            return None
        for line in res.stdout.splitlines():
            if line.strip():
                files.add(normalize_path(line))

    status_res = run_git(["status", "--porcelain", "-uall"])
    if status_res.returncode != 0:
        return None
    for line in status_res.stdout.splitlines():
        if len(line) < 4:
            continue
        raw_path = line[3:].strip()
        if " -> " in raw_path:
            raw_path = raw_path.split(" -> ", 1)[1].strip()
        if raw_path:
            files.add(normalize_path(raw_path))

    return sorted(files)


def evaluate_scope(
    plan_path: Path, changed_files_arg: str | None, allow_tests: bool
) -> CheckResult:
    """Compare modified, staged, and untracked files against Target Files in PLAN.md."""
    if not plan_path.is_file():
        return CheckResult("scope_check", False, "", errors=[f"Plan file not found: {plan_path}"])

    targets = extract_target_files(plan_path)
    targets.add("PLAN.md")
    targets.add(normalize_path(plan_path.name))

    if changed_files_arg is not None:
        changed = [normalize_path(item) for item in changed_files_arg.split(",") if item.strip()]
    else:
        git_files = get_git_changed_files()
        if git_files is None:
            return CheckResult(
                "scope_check",
                False,
                "",
                errors=["Not inside a git repository. Provide --changed-files or run inside git."],
            )
        changed = git_files

    drift = [
        f
        for f in changed
        if not (f == ".specra" or f.startswith(".specra/"))
        and not any(matches_target(f, pat) for pat in targets)
        and not (allow_tests and is_test_file(f))
    ]

    if drift:
        errors = ["Scope drift detected outside approved Target Files:"] + [f"  - {f}" for f in drift]
        return CheckResult("scope_check", False, "", errors=errors)

    return CheckResult("scope_check", True, f"OK: Scope check passed ({len(changed)} changed file(s) within plan).")


def get_diff_text(diff_file: Path | None) -> tuple[str | None, str | None]:
    """Read unified diff from file or current git working tree + index."""
    if diff_file is not None:
        if not diff_file.is_file():
            return None, f"Diff file not found: {diff_file}"
        return diff_file.read_text(encoding="utf-8", errors="replace"), None

    if run_git(["rev-parse", "--is-inside-work-tree"]).returncode != 0:
        return None, "Not inside a git repository. Run inside a git repo or pass --diff-file."

    unstaged = run_git(["diff", "--no-color"])
    staged = run_git(["diff", "--cached", "--no-color"])
    if unstaged.returncode != 0 or staged.returncode != 0:
        return None, "Failed to read git diff."
    return unstaged.stdout + "\n" + staged.stdout, None


def evaluate_pre_ship(
    diff_file: Path | None,
    strict: bool,
    config: dict[str, object] | None = None,
    protected_overrides: list[str] | None = None,
    allow_protected: bool = False,
    max_deleted_override: int | None = None,
    allow_blast_radius: bool = False,
    verify_cmd_override: str | None = None,
    skip_verify_cmd: bool = False,
) -> CheckResult:
    """Scan diff, protected paths, blast-radius, and optional verify_cmd."""
    cfg = config if config is not None else dict(DEFAULT_CONFIG)
    diff_text, err = get_diff_text(diff_file)
    if diff_text is None:
        return CheckResult("pre_ship", False, "", errors=[err or "Unable to read diff."])

    current_file = "<unknown>"
    secrets_found: list[str] = []
    warnings_found: list[str] = []
    notes: list[str] = []
    flagged_env_files: set[str] = set()
    suppressed_secrets = 0

    allowlist_paths = [
        normalize_path(str(p)) for p in cfg.get("secret_allowlist_paths", [])
    ]
    allowlist_regexes: list[re.Pattern[str]] = []
    for raw_pat in cfg.get("secret_allowlist_patterns", []):
        try:
            allowlist_regexes.append(re.compile(str(raw_pat)))
        except re.error as exc:
            return CheckResult(
                "pre_ship",
                False,
                "",
                errors=[f"Invalid regex in secret_allowlist_patterns '{raw_pat}': {exc}"],
            )

    if diff_file is None:
        changed_files = get_git_changed_files() or []
        for changed in changed_files:
            if is_blocked_env_file(changed) and changed not in flagged_env_files:
                flagged_env_files.add(changed)
                secrets_found.append(f"Blocked .env file in working tree: {changed}")

        if not allow_protected:
            prot_patterns = [
                normalize_path(str(p))
                for p in (protected_overrides if protected_overrides else cfg.get("protected_paths", []))
            ]
            for changed in changed_files:
                if any(fnmatch.fnmatch(changed, pat) for pat in prot_patterns):
                    secrets_found.append(f"[FAIL] Protected Path Modified: {changed}")

        if not allow_blast_radius:
            max_del = max_deleted_override if max_deleted_override is not None else int(cfg.get("max_deleted_lines", 300))
            total_del, ranked_del = get_deleted_line_stats()
            if total_del > max_del:
                top_str = ", ".join(f"{f} (-{n})" for f, n in ranked_del[:3] if n > 0)
                secrets_found.append(
                    f"[FAIL] Blast-Radius Exceeded: {total_del} deleted lines > limit {max_del} ({top_str})"
                )

    for line_no, raw_line in enumerate(diff_text.splitlines(), start=1):
        if raw_line.startswith("+++ "):
            current_file = parse_diff_header_path(raw_line[4:])
            if is_blocked_env_file(current_file) and current_file not in flagged_env_files:
                flagged_env_files.add(current_file)
                secrets_found.append(f"Blocked .env file in diff: {current_file}")
            continue

        if not raw_line.startswith("+") or raw_line.startswith("+++"):
            continue

        added = raw_line[1:]
        file_allowlisted = any(matches_target(current_file, pat) for pat in allowlist_paths)
        inline_allowlisted = bool(ALLOW_SECRET_RE.search(added))

        candidates: list[str] = []
        matched_regex = False
        for label, pattern in SECRET_PATTERNS:
            m = pattern.search(added)
            if m:
                matched_text = m.group(0)
                if any(rx.search(matched_text) or rx.search(added) for rx in allowlist_regexes):
                    suppressed_secrets += 1
                    matched_regex = True
                    continue
                candidates.append(f"Secret pattern ({label}) in {current_file} (diff line {line_no})")
                matched_regex = True

        if not matched_regex:
            for assign_match in CREDENTIAL_ASSIGN_RE.finditer(added):
                secret_val = assign_match.group(1)
                if (
                    len(secret_val) >= MIN_ENTROPY_LEN
                    and not is_false_positive_secret(secret_val, added)
                    and shannon_entropy(secret_val) >= MIN_ENTROPY_THRESHOLD
                ):
                    if any(rx.search(secret_val) or rx.search(added) for rx in allowlist_regexes):
                        suppressed_secrets += 1
                        continue
                    candidates.append(
                        f"High-entropy credential assignment in {current_file} (diff line {line_no})"
                    )

        if candidates:
            if inline_allowlisted or file_allowlisted:
                suppressed_secrets += len(candidates)
            else:
                secrets_found.extend(candidates)

        for label, pattern in ALWAYS_DEBUG_PATTERNS:
            if pattern.search(added):
                warnings_found.append(f"Debug marker ({label}) in {current_file} (diff line {line_no})")

        if not is_test_file(current_file):
            for label, pattern in PROD_ONLY_DEBUG_PATTERNS:
                if pattern.search(added):
                    warnings_found.append(f"Debug marker ({label}) in {current_file} (diff line {line_no})")

    if not skip_verify_cmd:
        v_cmd = verify_cmd_override if verify_cmd_override is not None else str(cfg.get("verify_cmd", "")).strip()
        if v_cmd:
            v_timeout = int(cfg.get("verify_timeout", 120))
            try:
                vres = subprocess.run(
                    v_cmd,
                    shell=True,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=v_timeout,
                    check=False,
                )
                if vres.returncode == 0:
                    notes.append(f"[PASS] Verification command succeeded: {v_cmd}")
                else:
                    combined = (vres.stdout + "\n" + vres.stderr).strip()
                    snippet = combined[:300] + ("..." if len(combined) > 300 else "")
                    secrets_found.append(
                        f"Verification command failed (exit {vres.returncode}): {snippet or '(no output)'}"
                    )
            except subprocess.TimeoutExpired:
                secrets_found.append(f"Verification command timed out after {v_timeout}s: {v_cmd}")

    if suppressed_secrets > 0:
        notes.append(
            f"[INFO] {suppressed_secrets} secret finding(s) suppressed via allowlist/inline marker."
        )

    ok = not secrets_found and not (strict and warnings_found)
    summary_parts = list(notes)
    if ok:
        summary_parts.append(
            f"OK: Pre-ship check passed ({len(secrets_found)} issue(s), {len(warnings_found)} warning(s))."
        )
    summary = "\n".join(summary_parts) if ok else "\n".join(notes)
    return CheckResult(
        "pre_ship",
        ok,
        summary,
        errors=secrets_found,
        warnings=warnings_found,
        suppressed_secrets=suppressed_secrets,
    )


def derive_ship_next_action(results: list[CheckResult]) -> str:
    """Return a deterministic Next Action hint based on audit_workflow results."""
    all_errors = [err for r in results for err in r.errors]
    if not all_errors:
        all_warnings = [w for r in results for w in r.warnings]
        if all_warnings:
            return "Clean up debug warnings or run with --strict to enforce zero warnings."
        return "Ready to commit and ship."

    joined = "\n".join(all_errors)
    if "Protected Path Modified:" in joined:
        return "Revert protected file edits or re-run with --allow-protected if intentional."
    if "Blast-Radius Exceeded:" in joined:
        return "Split large deletions into smaller PRs or pass --allow-blast-radius if intentional."
    if "Verification command failed" in joined or "Verification command timed out" in joined:
        return "Fix the failing tests/linter reported by --verify-cmd and re-run."
    if "Secret pattern" in joined or "High-entropy" in joined or "Blocked .env" in joined:
        return "Remove leaked credentials/.env files or mark test fixtures with '# specra:ignore-secret'."
    if "Scope drift detected" in joined:
        return "Revert unlisted files, add them to Target Files in PLAN.md, or pass --allow-tests."
    for r in results:
        if r.name == "plan" and not r.ok:
            return "Add missing sections or replace TODO/TBD placeholders in PLAN.md and re-run --plan."
    return "Resolve the reported errors above and re-run."


def emit_results(results: list[CheckResult], output_format: str) -> int:
    """Emit text or JSON output and return 0 if all checks passed, else 1."""
    overall_ok = all(r.ok for r in results)
    exit_code = 0 if overall_ok else 1
    next_action = derive_ship_next_action(results)
    total_suppressed = sum(r.suppressed_secrets for r in results)

    if output_format == "json":
        payload = {
            "skill": "specra-ship",
            "status": "pass" if overall_ok else "fail",
            "exit_code": exit_code,
            "next_action": next_action,
            "suppressed_secrets": total_suppressed,
            "checks": {
                r.name: {
                    "ok": r.ok,
                    "errors": r.errors,
                    "warnings": r.warnings,
                    **(
                        {"suppressed_secrets": r.suppressed_secrets}
                        if r.name == "pre_ship"
                        else {}
                    ),
                }
                for r in results
            },
            "errors": [err for r in results for err in r.errors],
            "warnings": [warn for r in results for warn in r.warnings],
        }
        print(json.dumps(payload, indent=2))
        return exit_code

    for r in results:
        for warn in r.warnings:
            print(f"WARNING: {warn}", file=sys.stderr)
        for err in r.errors:
            prefix = "" if err.startswith("  -") else "ERROR: "
            print(f"{prefix}{err}", file=sys.stderr)
        if r.summary:
            print(r.summary)

    if not overall_ok:
        print(f"Next Action: {next_action}", file=sys.stderr)

    return exit_code


def install_git_hook() -> int:
    """Install or update the Specra pre-commit hook idempotently."""
    res = run_git(["rev-parse", "--git-path", "hooks"])
    if res.returncode != 0:
        print("ERROR: Not inside a git repository.", file=sys.stderr)
        return 1

    hooks_dir = Path(res.stdout.strip())
    hooks_dir.mkdir(parents=True, exist_ok=True)
    hook_path = hooks_dir / "pre-commit"

    script_posix = shlex.quote(Path(__file__).resolve().as_posix())
    block = (
        f"{HOOK_START}\n"
        "if command -v python3 >/dev/null 2>&1; then\n"
        f"  python3 {script_posix} --pre-ship\n"
        "else\n"
        f"  python {script_posix} --pre-ship\n"
        "fi\n"
        f"{HOOK_END}"
    )

    if hook_path.is_file():
        existing = hook_path.read_text(encoding="utf-8")
        pattern = re.compile(rf"{re.escape(HOOK_START)}.*?{re.escape(HOOK_END)}", re.DOTALL)
        if pattern.search(existing):
            updated = pattern.sub(block, existing)
        else:
            sep = "" if existing.endswith("\n") or not existing else "\n"
            updated = f"{existing}{sep}{block}\n"
    else:
        updated = f"#!/usr/bin/env sh\n{block}\n"

    hook_path.write_text(updated, encoding="utf-8")
    os.chmod(hook_path, 0o755)
    print(f"OK: Installed Specra pre-commit hook at '{hook_path}'.")
    return 0


def uninstall_git_hook() -> int:
    """Remove only the Specra pre-commit block from the git hook."""
    res = run_git(["rev-parse", "--git-path", "hooks"])
    if res.returncode != 0:
        print("ERROR: Not inside a git repository.", file=sys.stderr)
        return 1

    hook_path = Path(res.stdout.strip()) / "pre-commit"
    if not hook_path.is_file():
        print("OK: No pre-commit hook found.")
        return 0

    existing = hook_path.read_text(encoding="utf-8")
    pattern = re.compile(rf"\n?{re.escape(HOOK_START)}.*?{re.escape(HOOK_END)}\n?", re.DOTALL)
    updated = pattern.sub("\n", existing).strip()

    if not updated or updated == "#!/usr/bin/env sh":
        hook_path.unlink()
        print(f"OK: Removed empty pre-commit hook '{hook_path}'.")
    else:
        hook_path.write_text(updated + "\n", encoding="utf-8")
        print(f"OK: Removed Specra block from '{hook_path}'.")
    return 0


def run_cleanup(dry_run: bool) -> int:
    """Remove completed Specra workflow artifacts without touching source files."""
    base = get_git_root() or Path(".")
    candidates = [
        base / "PLAN.md",
        base / "HANDOFF.md",
        base / ".specra" / "PLAN.md",
        base / ".specra" / "HANDOFF.md",
    ]
    removed: list[str] = []
    for item in candidates:
        if item.is_file():
            if not dry_run:
                item.unlink()
            removed.append(str(item))

    for d in (base / ".specra/debug/archive", base / ".specra/debug", base / ".specra"):
        if d.is_dir() and not any(d.iterdir()):
            if not dry_run:
                d.rmdir()
            removed.append(str(d) + "/")

    prefix = "DRY-RUN: Would remove" if dry_run else "OK: Cleaned up"
    print(f"{prefix} {len(removed)} Specra artifact(s).")
    return 0


def run_init(force: bool, install_hook: bool) -> int:
    """Bootstrap .specra/config.json, ensure .specra/ is gitignored, and optionally install hook."""
    base = get_git_root() or Path(".")
    specra_dir = base / ".specra"
    specra_dir.mkdir(parents=True, exist_ok=True)
    cfg_path = specra_dir / "config.json"

    if cfg_path.exists() and not force:
        print(f"OK: Existing config preserved at '{cfg_path}' (pass --force to overwrite).")
    else:
        cfg = dict(DEFAULT_CONFIG)
        cfg["verify_cmd"] = detect_verify_cmd(base)
        cfg_path.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
        print(f"OK: Wrote Specra config to '{cfg_path}' (verify_cmd={cfg['verify_cmd']!r}).")

    gitignore = base / ".gitignore"
    if gitignore.is_file():
        existing = gitignore.read_text(encoding="utf-8", errors="replace")
        lines = existing.splitlines()
        if ".specra/" not in [ln.strip() for ln in lines]:
            sep = "" if not existing or existing.endswith("\n") else "\n"
            gitignore.write_text(f"{existing}{sep}.specra/\n", encoding="utf-8")
    else:
        gitignore.write_text(".specra/\n", encoding="utf-8")

    if install_hook:
        return install_git_hook()
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Build CLI argument parser for audit_workflow.py."""
    parser = argparse.ArgumentParser(
        description="Specra-Ship workflow audit tool (plan, scope, and pre-ship gates)."
    )
    parser.add_argument("--init", action="store_true", help="Bootstrap .specra/config.json and .gitignore.")
    parser.add_argument("--force", action="store_true", help="Overwrite existing .specra/config.json during --init.")
    parser.add_argument("--config", type=Path, help="Path to config JSON (default: .specra/config.json).")
    parser.add_argument("--plan", type=Path, help="Path to PLAN.md (defaults to PLAN.md or .specra/PLAN.md).")
    parser.add_argument("--scope-check", "--scope", action="store_true", dest="scope_check", help="Verify changed files match Target Files in --plan.")
    parser.add_argument("--changed-files", help="Comma-separated changed file paths (overrides git diff for testing).")
    parser.add_argument("--allow-tests", action="store_true", help="Allow test files during --scope-check.")
    parser.add_argument("--pre-ship", action="store_true", help="Scan added diff lines, protected paths, blast-radius, and verify_cmd.")
    parser.add_argument("--diff-file", type=Path, help="Path to unified diff file (overrides git diff for testing).")
    parser.add_argument("--strict", action="store_true", help="Fail on any debug marker warnings during --pre-ship.")
    parser.add_argument("--protected-path", action="append", dest="protected_paths", help="Override protected path glob(s).")
    parser.add_argument("--allow-protected", action="store_true", help="Bypass protected path checks.")
    parser.add_argument("--max-deleted-lines", type=int, help="Override max_deleted_lines blast-radius limit.")
    parser.add_argument("--allow-blast-radius", action="store_true", help="Bypass blast-radius deleted lines limit.")
    parser.add_argument("--verify-cmd", help="Shell command to run as verification gate during --pre-ship/--all.")
    parser.add_argument("--skip-verify-cmd", action="store_true", help="Skip verify_cmd execution.")
    parser.add_argument("--all", action="store_true", help="Run --plan, --scope-check, and --pre-ship together.")
    parser.add_argument("--format", choices=("text", "json"), default="text", help="Output format (default: text).")
    parser.add_argument("--json", action="store_const", const="json", dest="format", help="Alias for --format json.")
    parser.add_argument("--install-git-hook", action="store_true", help="Install idempotent Specra pre-commit git hook.")
    parser.add_argument("--uninstall-git-hook", action="store_true", help="Remove Specra block from pre-commit git hook.")
    parser.add_argument("--cleanup", action="store_true", help="Remove completed Specra plan/handoff artifacts.")
    parser.add_argument("--dry-run", action="store_true", help="Preview --cleanup without deleting files.")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.init:
        return run_init(args.force, args.install_git_hook)
    if args.install_git_hook:
        return install_git_hook()
    if args.uninstall_git_hook:
        return uninstall_git_hook()
    if args.cleanup:
        return run_cleanup(args.dry_run)

    cfg, cfg_err = load_config(args.config)
    if cfg is None:
        return emit_results([CheckResult("config", False, "", errors=[cfg_err or "Invalid config."])], args.format)

    plan_path = resolve_plan_path(args.plan)
    pre_ship_kwargs = dict(
        config=cfg,
        protected_overrides=args.protected_paths,
        allow_protected=args.allow_protected,
        max_deleted_override=args.max_deleted_lines,
        allow_blast_radius=args.allow_blast_radius,
        verify_cmd_override=args.verify_cmd,
        skip_verify_cmd=args.skip_verify_cmd,
    )

    if args.all:
        results = [
            evaluate_plan(plan_path),
            evaluate_scope(plan_path, args.changed_files, args.allow_tests),
            evaluate_pre_ship(args.diff_file, args.strict, **pre_ship_kwargs),
        ]
        return emit_results(results, args.format)

    if args.scope_check:
        return emit_results([evaluate_scope(plan_path, args.changed_files, args.allow_tests)], args.format)

    if args.pre_ship:
        return emit_results([evaluate_pre_ship(args.diff_file, args.strict, **pre_ship_kwargs)], args.format)

    if args.plan:
        return emit_results([evaluate_plan(plan_path)], args.format)

    parser.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
