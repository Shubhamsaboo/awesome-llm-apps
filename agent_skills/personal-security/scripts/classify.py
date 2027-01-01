#!/usr/bin/env python3
"""Classify repository and runtime files from the canonical rule table.

The rules live only in references/file-classification.md. This tool is read-only:
it validates labels, derives dispositions, and reports removal candidates; it
never deletes, moves, or rewrites files.
"""
import argparse
import json
import re
import subprocess
import sys
from datetime import date
from pathlib import Path

from workspace_path import FORBIDDEN_RUNTIME_DIRS, ROOT, resolve_workspace

CLASSIFICATION = ROOT / "references" / "file-classification.md"
SCHEMA = ROOT / "references" / "check-results.schema.json"
LABEL_FIELDS = ("sensitivity", "lifecycle")
METADATA_FIELDS = ("review_after",)
LABEL_LINE = re.compile(r"^\s*(?:[-*]\s*)?Labels:\s*(.+?)\s*$", re.MULTILINE)
LABEL_ITEM = re.compile(r"^([a-z_]+)\s*[:=]\s*(.+)$")
PLACEHOLDER = re.compile(r"[<>]|\.\.\.")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
JSON_BLOCK = re.compile(r"```json\s*\n(.*?)\n```", re.DOTALL)
MAX_TEXT_BYTES = 2 * 1024 * 1024


def valid_date(value: str) -> bool:
    if not DATE_RE.fullmatch(value):
        return False
    try:
        date.fromisoformat(value)
        return True
    except ValueError:
        return False


def load_rules() -> dict:
    text = CLASSIFICATION.read_text(encoding="utf-8")
    blocks = JSON_BLOCK.findall(text)
    if len(blocks) != 1:
        raise ValueError("file-classification.md must contain exactly one JSON rules block")
    rules = json.loads(blocks[0])
    if not isinstance(rules, dict):
        raise ValueError("classification rules must be a JSON object")
    return rules


def validate_rules(rules: dict) -> list[str]:
    errors: list[str] = []
    if rules.get("schema_version") != 1:
        errors.append("classify: classification rules need schema_version 1")
    for key in ("sensitivity", "lifecycle", "disposition", "origins", "aging_rules"):
        value = rules.get(key)
        if not isinstance(value, dict) or not value:
            errors.append(f"classify: classification rules need non-empty {key}")

    if errors:
        return errors

    lifecycle_keys = set(rules["lifecycle"])
    origin_keys = set(rules["origins"])
    disposition_keys = set(rules["disposition"])
    sensitivity_keys = set(rules["sensitivity"])

    rules_list = rules.get("disposition_rules")
    if not isinstance(rules_list, list) or not rules_list:
        errors.append("classify: classification rules need disposition_rules")
        rules_list = []
    for index, rule in enumerate(rules_list, 1):
        if not isinstance(rule, dict):
            errors.append(f"classify: disposition rule {index} must be an object")
            continue
        allowed_lifecycle = rule.get("lifecycle", [])
        allowed_origins = rule.get("origin", [])
        disposition = rule.get("disposition")
        if not isinstance(allowed_lifecycle, list) or not allowed_lifecycle:
            errors.append(f"classify: disposition rule {index} needs lifecycle values")
        for value in allowed_lifecycle:
            if value not in lifecycle_keys:
                errors.append(f"classify: disposition rule {index} has unknown lifecycle {value}")
        if allowed_origins:
            if not isinstance(allowed_origins, list):
                errors.append(f"classify: disposition rule {index} origin must be a list")
            else:
                for value in allowed_origins:
                    if value not in origin_keys:
                        errors.append(f"classify: disposition rule {index} has unknown origin {value}")
        if disposition not in disposition_keys:
            errors.append(f"classify: disposition rule {index} has unknown disposition {disposition}")

    for origin, defaults in rules["origins"].items():
        if not isinstance(defaults, dict):
            errors.append(f"classify: origin {origin} must be an object")
            continue
        if defaults.get("sensitivity") not in sensitivity_keys:
            errors.append(f"classify: origin {origin} has unknown default sensitivity")
        if defaults.get("lifecycle") not in lifecycle_keys:
            errors.append(f"classify: origin {origin} has unknown default lifecycle")

    aging = rules.get("aging_rules", {})
    when_passed = aging.get("when_passed") if isinstance(aging, dict) else None
    if not isinstance(when_passed, dict) or not when_passed:
        errors.append("classify: aging_rules needs when_passed mappings")
    else:
        for lifecycle, disposition in when_passed.items():
            if lifecycle not in lifecycle_keys:
                errors.append(f"classify: aging_rules has unknown lifecycle {lifecycle}")
            if disposition not in disposition_keys:
                errors.append(f"classify: aging_rules has unknown disposition {disposition}")

    if SCHEMA.is_file():
        schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
        schema_values = schema.get("properties", {}).get("data_class", {}).get("enum", [])
        if set(schema_values) != sensitivity_keys:
            errors.append(
                "classify: check-results.schema.json data_class must match file-classification.md sensitivity values"
            )
    else:
        errors.append("classify: missing references/check-results.schema.json")

    return errors


def parse_labels(text: str) -> tuple[dict[str, str], list[str]]:
    labels: dict[str, str] = {}
    errors: list[str] = []
    header = re.split(r"(?m)^##\s+", text, maxsplit=1)[0]
    for match in LABEL_LINE.finditer(header):
        for item in re.split(r"[;,]\s*", match.group(1).strip()):
            if not item:
                continue
            pair = LABEL_ITEM.match(item.strip())
            if not pair:
                errors.append(f"invalid label item: {item!r}")
                continue
            key = pair.group(1).strip()
            value = pair.group(2).strip().strip("`\"'")
            if key not in LABEL_FIELDS and key not in METADATA_FIELDS:
                if key == "disposition":
                    errors.append("disposition is derived from lifecycle and origin; remove the disposition label")
                else:
                    errors.append(f"unknown label field: {key}")
                continue
            if not value or PLACEHOLDER.search(value):
                continue
            if key in labels:
                errors.append(f"duplicate label field: {key}")
                continue
            labels[key] = value
    return labels, errors


def derive_disposition(
    rules: dict,
    lifecycle: str,
    origin: str,
    review_after: str | None = None,
    today: date | None = None,
) -> str:
    aging = rules.get("aging_rules", {})
    aging_origin = aging.get("origin", "runtime")
    when_passed = aging.get("when_passed", {})
    if (
        review_after
        and origin == aging_origin
        and valid_date(review_after)
        and (today or date.today()) > date.fromisoformat(review_after)
        and lifecycle in when_passed
    ):
        return when_passed[lifecycle]
    for rule in rules["disposition_rules"]:
        if lifecycle not in rule.get("lifecycle", []):
            continue
        allowed_origins = rule.get("origin")
        if allowed_origins and origin not in allowed_origins:
            continue
        return rule["disposition"]
    return "review"


def effective_labels(
    rules: dict, origin: str, embedded: dict[str, str]
) -> tuple[dict[str, str], list[str]]:
    errors: list[str] = []
    defaults = rules["origins"][origin]
    sensitivity = embedded.get("sensitivity", defaults["sensitivity"])
    lifecycle = embedded.get("lifecycle", defaults["lifecycle"])
    if sensitivity not in rules["sensitivity"]:
        errors.append(f"unknown sensitivity: {sensitivity}")
    if lifecycle not in rules["lifecycle"]:
        errors.append(f"unknown lifecycle: {lifecycle}")
    if origin in ("source", "template") and sensitivity != "public":
        errors.append(
            f"public repository file must have sensitivity=public, got {sensitivity}"
        )
    review_after = embedded.get("review_after")
    if review_after is not None:
        if origin != "runtime":
            errors.append("review_after is only allowed for runtime files")
        elif not valid_date(review_after):
            errors.append(f"review_after must be YYYY-MM-DD, got {review_after}")
    result = {"sensitivity": sensitivity, "lifecycle": lifecycle}
    if review_after is not None:
        result["review_after"] = review_after
    return result, errors


def read_labels(path: Path) -> tuple[dict[str, str], list[str]]:
    if path.suffix.lower() not in (".md", ".txt") or path.is_symlink():
        return {}, []
    try:
        if path.stat().st_size > MAX_TEXT_BYTES:
            return {}, []
        text = path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return {}, []
    return parse_labels(text)


def make_record(
    rules: dict, path: Path, origin: str, embedded: dict[str, str]
) -> tuple[dict, list[str]]:
    labels, errors = effective_labels(rules, origin, embedded)
    if errors:
        return {}, errors
    disposition = derive_disposition(
        rules, labels["lifecycle"], origin, labels.get("review_after")
    )
    record = {
        "path": str(path),
        "origin": origin,
        "sensitivity": labels["sensitivity"],
        "lifecycle": labels["lifecycle"],
        "disposition": disposition,
    }
    if "review_after" in labels:
        record["review_after"] = labels["review_after"]
    return record, []


def git_lines(args: list[str]) -> list[str]:
    try:
        output = subprocess.check_output(
            ["git", *args],
            cwd=ROOT,
            text=True,
            stderr=subprocess.DEVNULL,
        )
    except (subprocess.CalledProcessError, FileNotFoundError):
        return []
    return [line for line in output.splitlines() if line]


def repo_runtime_errors() -> list[str]:
    errors: list[str] = []
    for name in FORBIDDEN_RUNTIME_DIRS:
        if (ROOT / name).exists():
            errors.append(f"classify: runtime data must live outside the repo: {name}/")
    return errors


def classify_repo(rules: dict) -> tuple[list[dict], list[str]]:
    records: list[dict] = []
    errors = repo_runtime_errors()
    tracked = set(git_lines(["ls-files"]))
    for relative in sorted(tracked):
        path = ROOT / relative
        origin = "template" if relative.split("/", 1)[0] == "templates" else "source"
        embedded, label_errors = read_labels(path)
        if label_errors:
            errors.extend(f"{relative}: {error}" for error in label_errors)
            continue
        record, record_errors = make_record(rules, path, origin, embedded)
        if record_errors:
            errors.extend(f"{relative}: {error}" for error in record_errors)
            continue
        record["path"] = relative
        records.append(record)

    generated = git_lines(
        ["ls-files", "--others", "--ignored", "--exclude-standard", "--directory"]
    )
    for relative in sorted(set(generated)):
        if relative.rstrip("/").split("/", 1)[0] in FORBIDDEN_RUNTIME_DIRS:
            continue
        record, record_errors = make_record(rules, ROOT / relative, "generated", {})
        if record_errors:
            errors.extend(f"{relative}: {error}" for error in record_errors)
            continue
        record["path"] = relative
        records.append(record)

    return records, errors


def classify_workspace(rules: dict, workspace: Path) -> tuple[list[dict], list[str]]:
    records: list[dict] = []
    errors: list[str] = []
    if not workspace.exists():
        return records, errors
    for path in sorted(workspace.rglob("*")):
        if not path.is_file() or path.is_symlink():
            continue
        relative = str(path.relative_to(workspace))
        embedded, label_errors = read_labels(path)
        if label_errors:
            errors.extend(f"{relative}: {error}" for error in label_errors)
            continue
        record, record_errors = make_record(rules, path, "runtime", embedded)
        if record_errors:
            errors.extend(f"{relative}: {error}" for error in record_errors)
            continue
        record["path"] = relative
        records.append(record)
    return records, errors


def resolve_runtime(explicit: str | None) -> Path | None:
    if explicit:
        return resolve_workspace(explicit)
    workspace = resolve_workspace(None)
    if workspace.exists():
        return workspace
    return None


def print_records(records: list[dict], include_public: bool) -> None:
    for record in records:
        if (
            not include_public
            and record["origin"] in ("source", "template")
            and record["disposition"] == "keep"
        ):
            continue
        line = (
            f"{record['path']}\t"
            f"{record['origin']}\t"
            f"sensitivity={record['sensitivity']}\t"
            f"lifecycle={record['lifecycle']}\t"
            f"disposition={record['disposition']}"
        )
        if record.get("review_after"):
            line += f"\treview_after={record['review_after']}"
        print(line)


def self_test() -> int:
    rules = load_rules()
    errors = validate_rules(rules)
    if errors:
        print("classify self-test failed: " + "; ".join(errors), file=sys.stderr)
        return 1

    parsed, label_errors = parse_labels("Labels: sensitivity=sensitive; lifecycle=current\n")
    if label_errors or parsed != {"sensitivity": "sensitive", "lifecycle": "current"}:
        print("classify self-test failed: label parser", file=sys.stderr)
        return 1
    placeholders, label_errors = parse_labels("Labels: sensitivity=<value>; lifecycle=<value>\n")
    if label_errors or placeholders:
        print("classify self-test failed: placeholders should be unset", file=sys.stderr)
        return 1
    examples, label_errors = parse_labels(
        "# Doc\n\n## Example\n\nLabels: sensitivity=sensitive; lifecycle=current\n"
    )
    if label_errors or examples:
        print("classify self-test failed: examples below a section heading should be ignored", file=sys.stderr)
        return 1
    _, label_errors = parse_labels("Labels: sensitivity=sensitive; disposition=keep\n")
    if not label_errors:
        print("classify self-test failed: derived disposition label should be rejected", file=sys.stderr)
        return 1
    parsed, label_errors = parse_labels(
        "Labels: sensitivity=sensitive; lifecycle=review_due; review_after=2026-01-01\n"
    )
    if label_errors or parsed.get("review_after") != "2026-01-01":
        print("classify self-test failed: review_after metadata parser", file=sys.stderr)
        return 1
    placeholders, label_errors = parse_labels(
        "Labels: sensitivity=<value>; lifecycle=<value>; review_after=<YYYY-MM-DD>\n"
    )
    if label_errors or placeholders:
        print("classify self-test failed: metadata placeholders should be unset", file=sys.stderr)
        return 1
    _, label_errors = effective_labels(rules, "runtime", {"review_after": "2026-13-40"})
    if not label_errors:
        print("classify self-test failed: invalid review_after date accepted", file=sys.stderr)
        return 1
    _, label_errors = effective_labels(rules, "source", {"review_after": "2026-01-01"})
    if not label_errors:
        print("classify self-test failed: non-runtime review_after accepted", file=sys.stderr)
        return 1

    cases = [
        ("hold", "runtime", "hold", None),
        ("current", "runtime", "keep", None),
        ("review_due", "runtime", "review", None),
        ("obsolete", "generated", "remove_candidate", None),
        ("superseded", "generated", "remove_candidate", None),
        ("obsolete", "runtime", "archive", None),
        ("superseded", "source", "archive", None),
        ("review_due", "runtime", "review", "2999-01-01"),
        ("review_due", "runtime", "archive", "2025-01-01"),
        ("current", "runtime", "review", "2025-01-01"),
        ("hold", "runtime", "hold", "2025-01-01"),
    ]
    for lifecycle, origin, expected, review_after in cases:
        actual = derive_disposition(
            rules, lifecycle, origin, review_after, today=date(2026, 1, 1)
        )
        if actual != expected:
            print(
                f"classify self-test failed: {origin}/{lifecycle}/{review_after} -> {actual}, expected {expected}",
                file=sys.stderr,
            )
            return 1

    print("classify self-test: OK")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", help="override the runtime data directory")
    parser.add_argument("--all", action="store_true", help="include current public files in output")
    parser.add_argument("--json", action="store_true", help="emit machine-readable output")
    parser.add_argument("--check", action="store_true", help="validate rules, labels, and boundary")
    parser.add_argument("--self-test", action="store_true", help="run built-in fixture checks")
    args = parser.parse_args()

    if args.self_test:
        return self_test()

    try:
        rules = load_rules()
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"classify: failed to load rules: {exc}", file=sys.stderr)
        return 1

    errors = validate_rules(rules)
    repo_records, repo_errors = classify_repo(rules)
    errors.extend(repo_errors)

    try:
        workspace = resolve_runtime(args.workspace)
    except ValueError as exc:
        print(f"classify: {exc}", file=sys.stderr)
        return 2
    if args.workspace and (workspace is None or not workspace.exists()):
        print(f"classify: workspace does not exist: {args.workspace}", file=sys.stderr)
        return 2

    runtime_records, runtime_errors = (
        classify_workspace(rules, workspace) if workspace else ([], [])
    )
    errors.extend(runtime_errors)

    if errors:
        print("classify: FAIL", file=sys.stderr)
        for error in errors:
            print(f"- {error}", file=sys.stderr)
        return 1

    if args.check:
        print(
            "classify: OK "
            f"({len(repo_records)} repo entries, {len(runtime_records)} runtime entries)"
        )
        return 0

    if args.json:
        print(json.dumps({"repo": repo_records, "runtime": runtime_records}, indent=2))
        return 0

    print_records(repo_records + runtime_records, include_public=args.all)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
