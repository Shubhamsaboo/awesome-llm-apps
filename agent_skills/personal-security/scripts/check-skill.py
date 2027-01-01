#!/usr/bin/env python3
"""Check the single-skill repository, its references, and eval cases."""
import json
import sys
from pathlib import Path

from workspace_path import FORBIDDEN_RUNTIME_DIRS, ROOT

REQUIRED_PATHS = [
    ROOT / "SKILL.md",
    ROOT / "references" / "access-and-automation.md",
    ROOT / "references" / "evidence-collection.md",
    ROOT / "references" / "security-model.md",
    ROOT / "references" / "finding-rules.md",
    ROOT / "references" / "account-classification-and-prioritization.md",
    ROOT / "references" / "file-classification.md",
    ROOT / "references" / "host-notes.md",
    ROOT / "references" / "baseline-controls.md",
    ROOT / "guides" / "01-accounts" / "data-use-and-training.md",
    ROOT / "references" / "check-results.schema.json",
    ROOT / "evals" / "evals.json",
    ROOT / "evals" / "README.md",
    ROOT / "templates" / "finding-review.md",
    ROOT / "templates" / "session-notes.md",
    ROOT / "templates" / "evidence-packet.md",
    ROOT / "templates" / "needs-user.md",
    ROOT / "references" / "data-layout.md",
    ROOT / "scripts" / "workspace_path.py",
    ROOT / "scripts" / "init-workspace.py",
    ROOT / "scripts" / "classify.py",
    ROOT / "AGENTS.md",
]

REQUIRED_BODY_TERMS = [
    "Good",
    "Bad",
    "Unknown",
    "approval",
    "UNKNOWN",
    "CAPABILITY_GAP",
    "browser",
    "full register",
    "needs-user",
    "PERSONAL_SECURITY_HOME",
    "file-classification.md",
    "security-model.md",
    "access-and-automation.md",
    "chat-output-and-transcripts",
    "session-notes.md",
    "data-use-and-training.md",
]


def frontmatter(text: str) -> dict[str, str] | None:
    if not text.startswith("---\n"):
        return None
    end = text.find("\n---\n", 4)
    if end == -1:
        return None
    values = {}
    for line in text[4:end].splitlines():
        if not line or line.startswith((" ", "\t")) or ":" not in line:
            continue
        key, value = line.split(":", 1)
        values[key.strip()] = value.strip().strip("\"'")
    return values


def check_evals(errors: list[str]) -> None:
    path = ROOT / "evals" / "evals.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        errors.append(f"invalid eval JSON: {exc}")
        return
    if not isinstance(data, dict) or data.get("schema_version") != 1:
        errors.append("evals.json needs schema_version 1")
        return
    evals = data.get("evals")
    if not isinstance(evals, list):
        errors.append("evals.json needs an evals list")
        return
    kinds = {}
    for group in evals:
        if not isinstance(group, dict) or not isinstance(group.get("cases"), list):
            errors.append("each eval group needs a cases list")
            continue
        kinds[group.get("type")] = group["cases"]
    for kind in ("trigger", "output"):
        if not kinds.get(kind):
            errors.append(f"evals.json needs {kind} cases")
    for case in kinds.get("trigger", []):
        if not isinstance(case.get("prompt"), str) or not case["prompt"].strip():
            errors.append("trigger case needs a prompt")
        if not isinstance(case.get("must_load"), bool):
            errors.append("trigger case needs boolean must_load")
    for case in kinds.get("output", []):
        if not isinstance(case.get("name"), str) or not case["name"].strip():
            errors.append("output case needs a name")
        if not isinstance(case.get("assert"), str) or not case["assert"].strip():
            errors.append("output case needs an assert")


def main() -> int:
    errors = []
    for path in REQUIRED_PATHS:
        if not path.is_file():
            errors.append(f"missing required file: {path.relative_to(ROOT)}")

    if (ROOT / "skills").exists():
        errors.append("single-skill repo must not have a skills/ directory")
    for runtime_dir in FORBIDDEN_RUNTIME_DIRS:
        if (ROOT / runtime_dir).exists():
            errors.append(
                f"runtime data directory must live outside the repo: {runtime_dir}/"
            )

    skill_path = ROOT / "SKILL.md"
    if skill_path.is_file():
        text = skill_path.read_text(encoding="utf-8")
        meta = frontmatter(text)
        if meta is None:
            errors.append("SKILL.md has no YAML frontmatter")
        else:
            if meta.get("name") != ROOT.name:
                errors.append(
                    f"SKILL.md name ({meta.get('name')!r}) must match repo/skill directory ({ROOT.name!r})"
                )
            if "use when" not in meta.get("description", "").lower():
                errors.append("SKILL.md description must include 'Use when'")
        if len(text.splitlines()) > 500:
            errors.append("SKILL.md is longer than 500 lines; keep it concise")
        for term in REQUIRED_BODY_TERMS:
            if term.lower() not in text.lower():
                errors.append(f"SKILL.md missing required concept: {term}")

    agents_path = ROOT / "AGENTS.md"
    if agents_path.is_file():
        if "SKILL.md" not in agents_path.read_text(encoding="utf-8"):
            errors.append("AGENTS.md must point to the skill at SKILL.md")
        if "skills/" in agents_path.read_text(encoding="utf-8"):
            errors.append("AGENTS.md must not point to a skills/ subdirectory")

    check_evals(errors)

    if errors:
        print("check-skill: FAIL", file=sys.stderr)
        for error in errors:
            print(f"- {error}", file=sys.stderr)
        return 1
    print("check-skill: OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
