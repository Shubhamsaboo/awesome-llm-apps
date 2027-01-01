#!/usr/bin/env python3
"""Export the check ledger and asset register to CSV for external tools.

Reads the canonical JSONL ledger and asset-register.md, writes derived CSV
files under reports/data/. CSV is a derived view — the JSONL ledger remains
the authoritative record. Stdlib only.
"""
import argparse
import csv
import json
import re
import sys
from pathlib import Path

from workspace_path import resolve_workspace

CHECK_FIELDS = [
    "check_id", "asset_id", "device_ref", "check_area", "data_class",
    "result", "observed_value", "evidence_ref", "checked_at",
    "next_review", "reason", "notes", "attempted_modes",
    "blocked_by", "needs_user_action",
]

ASSET_ID_RE = re.compile(r"^A-\d{3}$")
HEADING_RE = re.compile(r"^#{1,6}\s+(.*)$")


def table_cells(line: str) -> list[str] | None:
    stripped = line.strip()
    if not stripped.startswith("|"):
        return None
    cells = [cell.strip() for cell in stripped.strip("|").split("|")]
    return cells


def is_separator(cells: list[str]) -> bool:
    return all(set(cell) <= {"-", ":", " "} for cell in cells)


def register_rows(workspace: Path) -> list[dict]:
    register = workspace / "asset-register.md"
    if not register.is_file():
        return []
    lines: list[str] | None = None
    for line in register.read_text(encoding="utf-8").splitlines():
        heading = HEADING_RE.match(line)
        if heading:
            if lines is not None:
                break
            if heading.group(1).strip().casefold() == "master rows":
                lines = []
            continue
        if lines is not None:
            lines.append(line)
    if lines is None:
        return []
    rows: list[list[str]] = []
    for line in lines:
        cells = table_cells(line)
        if cells is not None and not is_separator(cells):
            rows.append(cells)
    if not rows:
        return []
    header = [
        re.sub(r"[^a-z0-9]+", "_", cell.strip().strip("`").casefold()).strip("_")
        for cell in rows[0]
    ]
    out = []
    for cells in rows[1:]:
        record = {name: "" for name in header}
        for idx, name in enumerate(header):
            if idx < len(cells):
                record[name] = cells[idx].strip().strip("`")
        if ASSET_ID_RE.match(record.get("id", "")):
            out.append(record)
    return out


def ledger_rows(workspace: Path) -> list[dict]:
    ledger = workspace / "check-results.jsonl"
    if not ledger.is_file():
        return []
    rows = []
    for line in ledger.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return rows


def write_csv(path: Path, fieldnames: list[str], rows: list[dict]) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames,
                                extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({k: row.get(k, "") for k in fieldnames})
    return len(rows)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", help="override the private data directory")
    parser.add_argument("--output", help="output directory (default: <workspace>/reports/data)")
    args = parser.parse_args()
    try:
        workspace = resolve_workspace(args.workspace)
    except ValueError as exc:
        print(f"export-csv: {exc}", file=sys.stderr)
        return 2
    out_dir = Path(args.output) if args.output else workspace / "reports" / "data"

    checks = ledger_rows(workspace)
    assets = register_rows(workspace)
    actions = [
        row for row in checks
        if row.get("result") in {"FAIL", "UNKNOWN"} or row.get("needs_user_action")
    ]

    n_checks = write_csv(out_dir / "checks.csv", CHECK_FIELDS, checks)
    n_assets = write_csv(
        out_dir / "assets.csv",
        ["id", "generic_label_class", "what_it_protects", "impact",
         "access_recovery", "status", "next_action", "link"],
        assets,
    )
    n_actions = write_csv(
        out_dir / "actions.csv",
        ["asset_id", "check_area", "result", "needs_user_action",
         "reason", "next_review"],
        actions,
    )
    print(f"export-csv: {workspace}")
    print(f"  checks.csv  {n_checks} rows")
    print(f"  assets.csv  {n_assets} rows")
    print(f"  actions.csv {n_actions} rows")
    print(f"  -> {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
