#!/usr/bin/env python3
"""Validate check-results.jsonl against the public check-result schema.

Default mode fails on malformed rows, schema violations, duplicate IDs/pairs
(duplicate `(asset_id, check_area)` is allowed when `device_ref` differs),
unknown assets, dates out of order, unresolved local evidence refs, and asset
audit-status/ledger inconsistencies.

The results file lives in the private data directory (default
~/.personal-security, override with PERSONAL_SECURITY_HOME). Use --allow-empty
for an intentional empty/template results file. --coverage reports asset/check-area
gaps. --self-test runs an internal fixture without reading private data.
"""
import argparse
import json
import re
import sys
import tempfile
from datetime import date
from pathlib import Path

from workspace_path import ROOT, resolve_workspace

DEFAULT_SCHEMA = ROOT / "references" / "check-results.schema.json"
ACCOUNT_CLASSIFICATION = (
    ROOT / "references" / "account-classification-and-prioritization.md"
)

REQUIRED_DEFAULT = ("security", "privacy", "data_sharing", "retention", "recovery")
# Agent autonomy is material only for the AI-agent asset.
REQUIRED_EXTRA = {"A-010": ("agent_autonomy",)}
REQUIRED_OPTIONAL_ASSETS = {"A-009"}  # work queue; no required checks
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
ASSET_RE = re.compile(r"^A-\d{3}$")
HEADING_RE = re.compile(r"^#{1,6}\s+(.*?)\s*#*\s*$")
SEPARATOR_CELL_RE = re.compile(r"^:?-{3,}:?$")
JSON_BLOCK = re.compile(r"```json\s*\n(.*?)\n```", re.DOTALL)
AUDIT_STATUS_RE = re.compile(
    r"^\s*[-*]\s*Audit status:\s*`?([A-Za-z0-9_]+)`?\s*$", re.MULTILINE
)
STATUS_REASON_RE = re.compile(
    r"^\s*[-*]\s*Audit status reason(?:\s*\([^)]*\))?:\s*(.+?)\s*$",
    re.MULTILINE | re.IGNORECASE,
)
DECISION_RE = re.compile(
    r"^\s*[-*]\s*Decision(?:\s*/\s*rationale)?(?:\s*/\s*accepted risk)?:\s*(.+?)\s*$",
    re.MULTILINE | re.IGNORECASE,
)


def load_status_rules() -> dict:
    text = ACCOUNT_CLASSIFICATION.read_text(encoding="utf-8")
    blocks = JSON_BLOCK.findall(text)
    if len(blocks) != 1:
        raise ValueError("account classification must contain exactly one JSON status block")
    rules = json.loads(blocks[0])
    if not isinstance(rules, dict) or rules.get("schema_version") != 1:
        raise ValueError("account classification status rules need schema_version 1")
    if not isinstance(rules.get("audit_status"), dict) or not rules["audit_status"]:
        raise ValueError("account classification needs audit_status values")
    if not isinstance(rules.get("status_rules"), dict):
        raise ValueError("account classification needs status_rules")
    return rules


def safe_date(value: object) -> date | None:
    if not isinstance(value, str) or not DATE_RE.fullmatch(value):
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def table_cells(line: str) -> list[str] | None:
    stripped = line.strip()
    if not stripped.startswith("|"):
        return None
    return [cell.strip().strip("`") for cell in stripped.strip("|").split("|")]


def is_separator(cells: list[str]) -> bool:
    values = [cell.strip() for cell in cells if cell.strip()]
    return bool(values) and all(SEPARATOR_CELL_RE.fullmatch(cell) for cell in values)


def master_asset_rows(workspace: Path) -> tuple[list[tuple[str, str]], list[str]]:
    errors: list[str] = []
    register = workspace / "asset-register.md"
    if not register.is_file():
        return [], errors

    section_lines: list[str] | None = None
    for line in register.read_text(encoding="utf-8").splitlines():
        heading = HEADING_RE.match(line)
        if heading:
            if section_lines is not None:
                break
            if heading.group(1).strip().casefold() == "master rows":
                section_lines = []
            continue
        if section_lines is not None:
            section_lines.append(line)

    if section_lines is None:
        errors.append("asset-register.md: missing '## Master rows' section")
        return [], errors

    tables: list[list[list[str]]] = []
    current: list[list[str]] = []
    for line in section_lines:
        cells = table_cells(line)
        if cells is None:
            if current:
                tables.append(current)
                current = []
        else:
            current.append(cells)
    if current:
        tables.append(current)

    for table in tables:
        if not table:
            continue
        header = [cell.strip().strip("`").casefold() for cell in table[0]]
        if "id" not in header or "status" not in header:
            continue
        id_idx = header.index("id")
        status_idx = header.index("status")
        rows: list[tuple[str, str]] = []
        for cells in table[1:]:
            if is_separator(cells) or max(id_idx, status_idx) >= len(cells):
                continue
            asset = cells[id_idx].strip().strip("`")
            if not ASSET_RE.fullmatch(asset):
                continue
            rows.append((asset, cells[status_idx].strip().strip("`")))
        return rows, errors

    errors.append(
        "asset-register.md: '## Master rows' needs a table with ID and Status columns"
    )
    return [], errors


def asset_dir(workspace: Path) -> Path:
    """Asset notes live in assets/; fall back to the root for legacy layouts."""
    directory = workspace / "assets"
    return directory if directory.is_dir() else workspace


def known_assets(workspace: Path) -> set[str]:
    assets = {p.stem for p in asset_dir(workspace).glob("A-[0-9][0-9][0-9].md")}
    rows, _ = master_asset_rows(workspace)
    assets.update(asset for asset, _ in rows)
    return assets


def asset_statuses(workspace: Path) -> tuple[dict[str, str], list[str]]:
    statuses: dict[str, str] = {}
    rows, errors = master_asset_rows(workspace)
    for asset, status in rows:
        if status:
            statuses[asset] = status
    for path in sorted(asset_dir(workspace).glob("A-[0-9][0-9][0-9].md")):
        if not path.is_file() or path.is_symlink():
            continue
        match = AUDIT_STATUS_RE.search(path.read_text(encoding="utf-8"))
        if not match:
            continue
        note_status = match.group(1)
        asset = path.stem
        if asset in statuses and statuses[asset] != note_status:
            errors.append(
                f"{asset}: audit status mismatch: register={statuses[asset]}, note={note_status}"
            )
        else:
            statuses[asset] = note_status
    return statuses, errors


def note_field_ok(workspace: Path, asset: str, pattern: re.Pattern[str]) -> bool:
    path = asset_dir(workspace) / f"{asset}.md"
    if not path.is_file() or path.is_symlink():
        return False
    text = path.read_text(encoding="utf-8")
    for match in pattern.finditer(text):
        value = match.group(1).strip().strip("`").strip()
        if not value or "<" in value:
            continue
        if value.lower().startswith(("not decided", "todo")):
            continue
        return True
    return False


def status_errors(
    items: list[dict], workspace: Path, rules: dict, today: date | None = None
) -> list[str]:
    errors: list[str] = []
    statuses, parse_errors = asset_statuses(workspace)
    errors.extend(parse_errors)
    allowed = rules["audit_status"]
    requirements_by_status = rules.get("status_rules", {})
    today = today or date.today()
    known = known_assets(workspace)

    for asset in sorted(known):
        if asset not in statuses:
            errors.append(
                f"{asset}: missing audit status in asset-register.md or {asset}.md"
            )
            continue
        status = statuses[asset]
        if status not in allowed:
            errors.append(f"{asset}: unknown audit status {status}")
            continue
        requirements = requirements_by_status.get(status, {})
        rows = [item for item in items if item.get("asset_id") == asset]
        if requirements.get("requires_pass_result"):
            passes = [item for item in rows if item.get("result") == "PASS"]
            if not passes:
                errors.append(
                    f"{asset}: audit status validated requires at least one PASS ledger row"
                )
            elif requirements.get("stale_when_next_review_passed"):
                next_reviews = [
                    parsed
                    for item in passes
                    if (parsed := safe_date(item.get("next_review"))) is not None
                ]
                if next_reviews and max(next_reviews) < today:
                    errors.append(
                        f"{asset}: audit status validated is stale: latest PASS next_review passed"
                    )
        if requirements.get("requires_rationale") and not note_field_ok(
            workspace, asset, DECISION_RE
        ):
            errors.append(
                f"{asset}: audit status decided requires a decision/rationale"
            )
        if requirements.get("requires_reason") and not note_field_ok(
            workspace, asset, STATUS_REASON_RE
        ):
            errors.append(f"{asset}: audit status not_applicable requires a reason")
    return errors


def evidence_ok(ref: str, workspace: Path) -> bool:
    """Accept an official URL or a local path that resolves from the workspace/repo."""
    if ref.startswith(("http://", "https://")):
        return True
    path = Path(ref)
    if path.is_absolute():
        return path.exists()
    candidates = (workspace / ref, ROOT / ref, workspace.parent / ref)
    return any(candidate.exists() for candidate in candidates)


def schema_errors(item: object, schema: dict) -> list[str]:
    errors: list[str] = []
    if not isinstance(item, dict):
        return ["row must be a JSON object"]

    props = schema.get("properties", {})
    for field in schema.get("required", []):
        if field not in item:
            errors.append(f"missing required field {field}")

    for field, value in item.items():
        if field not in props:
            errors.append(f"unexpected field {field}")
            continue
        spec = props[field]
        if spec.get("type") == "string" and not isinstance(value, str):
            errors.append(f"{field} must be a string")
            continue
        if spec.get("type") == "array":
            if not isinstance(value, list):
                errors.append(f"{field} must be an array")
                continue
            if "minItems" in spec and len(value) < spec["minItems"]:
                errors.append(f"{field} must contain at least {spec['minItems']} item(s)")
            item_spec = spec.get("items", {})
            item_enum = item_spec.get("enum", [])
            for element in value:
                if not isinstance(element, str):
                    errors.append(f"{field} items must be strings")
                elif item_enum and element not in item_enum:
                    errors.append(f"{field} item must be one of {', '.join(item_enum)}")
            if (
                spec.get("uniqueItems")
                and all(isinstance(element, str) for element in value)
                and len(value) != len(set(value))
            ):
                errors.append(f"{field} items must be unique")
            continue
        if isinstance(value, str):
            if "minLength" in spec and len(value) < spec["minLength"]:
                errors.append(f"{field} must not be empty")
            if "enum" in spec and value not in spec["enum"]:
                errors.append(f"{field} must be one of {', '.join(spec['enum'])}")
            if "pattern" in spec and not re.fullmatch(spec["pattern"], value):
                errors.append(f"{field} does not match {spec['pattern']}")
            if spec.get("format") == "date" and safe_date(value) is None:
                errors.append(f"{field} must be a valid YYYY-MM-DD date")

    for rule in schema.get("allOf", []):
        condition = rule.get("if", {})
        required = condition.get("required", [])
        field = required[0] if required else None
        if not field:
            continue
        allowed = condition.get("properties", {}).get(field, {}).get("enum", [])
        if item.get(field) in allowed:
            for needed in rule.get("then", {}).get("required", []):
                if not item.get(needed):
                    errors.append(f"{needed} is required for {field}={item.get(field)}")

    return errors


def extra_errors(items: list[dict], workspace: Path, check_evidence: bool) -> list[str]:
    errors: list[str] = []
    known = known_assets(workspace)
    seen_ids: set[str] = set()
    seen_pairs: set[tuple[str, str, str]] = set()

    for item in items:
        check_id = item["check_id"]
        asset = item["asset_id"]
        area = item["check_area"]

        if asset not in known:
            errors.append(f"{check_id}: unknown asset_id {asset}")
        if check_id in seen_ids:
            errors.append(f"duplicate check_id: {check_id}")
        seen_ids.add(check_id)

        pair = (asset, area, item.get("device_ref") or "")
        if pair in seen_pairs:
            label = f"{asset}/{area}"
            if item.get("device_ref"):
                label += f" [{item['device_ref']}]"
            errors.append(f"duplicate (asset_id, check_area): {label}")
        seen_pairs.add(pair)

        checked = safe_date(item.get("checked_at"))
        next_review = safe_date(item.get("next_review"))
        if checked and next_review and next_review <= checked:
            errors.append(
                f"{check_id}: next_review ({next_review}) must be after checked_at ({checked})"
            )

        if check_evidence and not evidence_ok(item["evidence_ref"], workspace):
            errors.append(f"{check_id}: evidence_ref does not resolve: {item['evidence_ref']}")

    return errors


def coverage(items: list[dict], workspace: Path) -> int:
    covered = {(item["asset_id"], item["check_area"]) for item in items}
    known = known_assets(workspace)
    unknown = sorted({item["asset_id"] for item in items} - known)
    if unknown:
        print("coverage: UNKNOWN ASSET", file=sys.stderr)
        for asset in unknown:
            print(f"- {asset}", file=sys.stderr)
        return 1

    missing: list[tuple[str, str]] = []
    optional: list[str] = []

    for asset in sorted(known):
        if asset in REQUIRED_OPTIONAL_ASSETS:
            optional.append(asset)
            continue
        areas = list(REQUIRED_DEFAULT) + list(REQUIRED_EXTRA.get(asset, ()))
        for area in areas:
            if (asset, area) not in covered:
                missing.append((asset, area))

    if missing:
        print("coverage: MISSING", file=sys.stderr)
        for asset, area in missing:
            print(f"- {asset} {area}", file=sys.stderr)

    if optional:
        stream = sys.stderr if missing else sys.stdout
        print(f"coverage: optional work queue: {', '.join(optional)}", file=stream)

    if missing:
        return 1

    if optional:
        print(f"coverage: OK ({len(optional)} optional work queue asset(s))")
    else:
        print("coverage: OK (all required checks present)")
    return 0


def load_items(results: Path, schema: dict) -> tuple[list[dict], list[str], int]:
    errors: list[str] = []
    items: list[dict] = []
    count = 0
    with results.open(encoding="utf-8") as handle:
        for lineno, line in enumerate(handle, 1):
            line = line.strip()
            if not line:
                continue
            count += 1
            try:
                item = json.loads(line)
            except json.JSONDecodeError as exc:
                errors.append(f"line {lineno}: invalid JSON: {exc.msg}")
                continue
            row_errors = schema_errors(item, schema)
            if row_errors:
                errors.extend(f"line {lineno}: {error}" for error in row_errors)
            else:
                items.append(item)
    return items, errors, count


def self_test() -> int:
    schema = json.loads(DEFAULT_SCHEMA.read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory() as temp:
        workspace = Path(temp) / "workspace"
        (workspace / "evidence").mkdir(parents=True)
        (workspace / "evidence" / "source.txt").write_text("source", encoding="utf-8")
        statuses = {
            "A-001": "validated",
            "A-009": "research_needed",
            "A-010": "research_needed",
        }
        for asset, status in statuses.items():
            (asset_dir(workspace) / f"{asset}.md").write_text(
                f"# {asset}\n\n- Audit status: `{status}`\n", encoding="utf-8"
            )
        (workspace / "asset-register.md").write_text(
            "# Asset register\n\n"
            "## Master rows\n\n"
            "| ID | Generic label / class | What it protects | Impact | "
            "Access / recovery | Status | Next action | Link |\n"
            "|---|---|---|---|---|---|---|---|\n"
            "| A-001 | Email A | primary email | High | self | `validated` | review | guide |\n\n"
            "## Decision / risk record\n\n"
            "| ID | Decision | Rationale | Accepted risk | Owner | Status |\n"
            "|---|---|---|---|---|---|\n"
            "| A-009 | Keep | test | test | Self | `bogus` |\n"
            "| A-999 | Keep | test | test | Self | `bogus` |\n",
            encoding="utf-8",
        )

        rows = []
        for area in REQUIRED_DEFAULT:
            rows.append(
                {
                    "check_id": f"A-001-{area}",
                    "asset_id": "A-001",
                    "check_area": area,
                    "data_class": "sensitive",
                    "result": "PASS",
                    "observed_value": "observed",
                    "evidence_ref": "evidence/source.txt",
                    "checked_at": "2026-01-01",
                    "next_review": "2026-02-01",
                }
            )
        for area in (*REQUIRED_DEFAULT, "agent_autonomy"):
            rows.append(
                {
                    "check_id": f"A-010-{area}",
                    "asset_id": "A-010",
                    "check_area": area,
                    "data_class": "sensitive",
                    "result": "UNKNOWN",
                    "reason": "not checked",
                    "attempted_modes": ["connector", "browser"],
                    "blocked_by": "needs_user_login",
                    "needs_user_action": "User signs in to the official account settings page",
                    "observed_value": "not checked",
                    "evidence_ref": "https://example.invalid/security",
                    "checked_at": "2026-01-01",
                    "next_review": "2026-02-01",
                }
            )

        for item in rows:
            errors = schema_errors(item, schema)
            if errors:
                print(f"check-results self-test failed: {errors}", file=sys.stderr)
                return 1
        errors = extra_errors(rows, workspace, check_evidence=True)
        if errors:
            print(f"check-results self-test failed: {errors}", file=sys.stderr)
            return 1
        if coverage(rows, workspace) != 0:
            print("check-results self-test failed: coverage", file=sys.stderr)
            return 1

        status_rules = load_status_rules()
        status_check = status_errors(rows, workspace, status_rules, today=date(2026, 1, 15))
        if status_check:
            print(f"check-results self-test failed: status validation: {status_check}", file=sys.stderr)
            return 1
        (asset_dir(workspace) / "A-009.md").write_text(
            "# A-009\n\n- Audit status: `bogus`\n", encoding="utf-8"
        )
        if not status_errors(rows, workspace, status_rules, today=date(2026, 1, 15)):
            print("check-results self-test failed: unknown audit status accepted", file=sys.stderr)
            return 1
        (asset_dir(workspace) / "A-009.md").write_text(
            "# A-009\n\n- Audit status: `decided`\n", encoding="utf-8"
        )
        if not status_errors(rows, workspace, status_rules, today=date(2026, 1, 15)):
            print("check-results self-test failed: decided without rationale accepted", file=sys.stderr)
            return 1
        (asset_dir(workspace) / "A-009.md").write_text(
            "# A-009\n\n- Audit status: `decided`\n"
            "- Decision / rationale / accepted risk: Keep and review yearly.\n",
            encoding="utf-8",
        )
        if status_errors(rows, workspace, status_rules, today=date(2026, 1, 15)):
            print("check-results self-test failed: valid decided status rejected", file=sys.stderr)
            return 1
        (workspace / "A-010.md").write_text(
            "# A-010\n\n- Audit status: `not_applicable`\n", encoding="utf-8"
        )
        if not status_errors(rows, workspace, status_rules, today=date(2026, 1, 15)):
            print("check-results self-test failed: not_applicable without reason accepted", file=sys.stderr)
            return 1
        (workspace / "A-010.md").write_text(
            "# A-010\n\n- Audit status: `not_applicable`\n"
            "- Audit status reason: No automated agents in use.\n",
            encoding="utf-8",
        )
        if status_errors(rows, workspace, status_rules, today=date(2026, 1, 15)):
            print("check-results self-test failed: valid not_applicable status rejected", file=sys.stderr)
            return 1
        if not status_errors(rows, workspace, status_rules, today=date(2026, 3, 1)):
            print("check-results self-test failed: stale validated status accepted", file=sys.stderr)
            return 1
        rows_without_pass = [item for item in rows if item.get("asset_id") != "A-001"]
        if not status_errors(rows_without_pass, workspace, status_rules, today=date(2026, 1, 15)):
            print("check-results self-test failed: validated without PASS accepted", file=sys.stderr)
            return 1

        bad = dict(rows[0])
        bad["result"] = "UNKNOWN"
        bad.pop("reason", None)
        if not schema_errors(bad, schema):
            print("check-results self-test failed: missing reason accepted", file=sys.stderr)
            return 1
        bad = dict(rows[0])
        bad["evidence_ref"] = "missing.txt"
        if not extra_errors([bad], workspace, check_evidence=True):
            print("check-results self-test failed: missing evidence accepted", file=sys.stderr)
            return 1
        bad = dict(rows[0])
        bad["next_review"] = "2025-12-31"
        if not extra_errors([bad], workspace, check_evidence=False):
            print("check-results self-test failed: bad date order accepted", file=sys.stderr)
            return 1
        bad = dict(rows[0])
        bad["attempted_modes"] = ["browser", "browser"]
        if not schema_errors(bad, schema):
            print("check-results self-test failed: duplicate attempted_modes accepted", file=sys.stderr)
            return 1
        (workspace / "asset-register.md").write_text(
            "# Asset register\n", encoding="utf-8"
        )
        _, master_errors = master_asset_rows(workspace)
        if not master_errors:
            print("check-results self-test failed: missing Master rows section accepted", file=sys.stderr)
            return 1

    print("check-results: self-test OK")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", help="private data directory (default: $PERSONAL_SECURITY_HOME or ~/.personal-security)")
    parser.add_argument("--results", help="override results JSONL path")
    parser.add_argument("--schema", default=str(DEFAULT_SCHEMA), help="override schema path")
    parser.add_argument("--coverage", action="store_true", help="report missing asset/check-area coverage")
    parser.add_argument("--allow-empty", action="store_true", help="allow an intentionally empty results file")
    parser.add_argument(
        "--no-check-evidence",
        action="store_true",
        help="skip local evidence_ref resolution (URLs are always accepted)",
    )
    parser.add_argument("--self-test", action="store_true", help="run an internal validator fixture")
    args = parser.parse_args()

    if args.self_test:
        return self_test()

    try:
        status_rules = load_status_rules()
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"check-results: failed to load status rules: {exc}", file=sys.stderr)
        return 2

    try:
        workspace = resolve_workspace(args.workspace)
    except ValueError as exc:
        print(f"check-results: {exc}", file=sys.stderr)
        return 2
    results = Path(args.results).expanduser() if args.results else workspace / "check-results.jsonl"
    if not results.is_absolute():
        results = (Path.cwd() / results).resolve()
    schema_path = Path(args.schema).expanduser()
    if not schema_path.is_absolute():
        schema_path = (Path.cwd() / schema_path).resolve()

    if not schema_path.exists():
        print(f"check-results: missing schema: {schema_path}", file=sys.stderr)
        return 2
    if not results.exists():
        print(f"check-results: missing results file: {results}", file=sys.stderr)
        return 2

    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    items, errors, count = load_items(results, schema)
    if not errors:
        errors.extend(extra_errors(items, workspace, check_evidence=not args.no_check_evidence))
        errors.extend(status_errors(items, workspace, status_rules))

    if errors:
        print("check-results: INVALID", file=sys.stderr)
        for error in errors:
            print(error, file=sys.stderr)
        return 1

    if count == 0 and not args.allow_empty:
        print(
            "check-results: EMPTY — no result rows; use --allow-empty for an intentional template/initial state",
            file=sys.stderr,
        )
        return 1

    if args.coverage:
        return coverage(items, workspace)

    if count == 0:
        print("check-results: OK (0 result(s); allowed with --allow-empty)")
        return 0

    print(f"check-results: OK ({count} result(s))")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
