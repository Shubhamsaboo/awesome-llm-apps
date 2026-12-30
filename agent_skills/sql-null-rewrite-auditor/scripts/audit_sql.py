#!/usr/bin/env python3
# Copyright 2026 Zuhal Karadavut
# SPDX-License-Identifier: Apache-2.0
"""Deterministic offline auditor for SQL three-valued logic (NULL) rewrite bugs.

Python 3 stdlib only, zero network calls. Strips SQL comments and single-quoted string
literals while preserving line numbers, parses optional CREATE TABLE NOT NULL schemas,
and reports 10 classic NULL-unsafe SQL patterns with concrete counterexamples.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import asdict, dataclass
from pathlib import Path


@dataclass(frozen=True)
class Finding:
    file: str
    line: int
    rule: str
    severity: str
    column: str | None
    snippet: str
    message: str
    counterexample: str
    safe_rewrite: str


def strip_comments_and_strings(sql: str) -> str:
    """Replace SQL comments and string literals with spaces while preserving newlines."""
    out: list[str] = []
    i = 0
    n = len(sql)
    while i < n:
        ch = sql[i]
        nxt = sql[i + 1] if i + 1 < n else ""
        if ch == "-" and nxt == "-":
            out.append("  ")
            i += 2
            while i < n and sql[i] != "\n":
                out.append(" ")
                i += 1
        elif ch == "/" and nxt == "*":
            out.append("  ")
            i += 2
            while i < n:
                if sql[i] == "*" and i + 1 < n and sql[i + 1] == "/":
                    out.append("  ")
                    i += 2
                    break
                out.append("\n" if sql[i] == "\n" else " ")
                i += 1
        elif ch == "'":
            out.append(" ")
            i += 1
            while i < n:
                if sql[i] == "'":
                    out.append(" ")
                    i += 1
                    if i < n and sql[i] == "'":
                        out.append(" ")
                        i += 1
                        continue
                    break
                out.append("\n" if sql[i] == "\n" else " ")
                i += 1
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def parse_not_null_columns(ddl_sql: str) -> set[str]:
    """Extract lowercase column names declared NOT NULL or PRIMARY KEY in CREATE TABLE DDL."""
    cleaned = strip_comments_and_strings(ddl_sql)
    not_null: set[str] = set()
    table_re = re.compile(
        r"\bCREATE\s+(?:TEMP(?:ORARY)?\s+)?TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?[\w.\"`]+\s*\(",
        re.IGNORECASE,
    )
    for match in table_re.finditer(cleaned):
        start = match.end()
        depth = 1
        pos = start
        while pos < len(cleaned) and depth > 0:
            if cleaned[pos] == "(":
                depth += 1
            elif cleaned[pos] == ")":
                depth -= 1
            pos += 1
        body = cleaned[start : pos - 1]
        # Split top-level comma-separated column definitions.
        parts: list[str] = []
        buf: list[str] = []
        d = 0
        for ch in body:
            if ch == "(":
                d += 1
                buf.append(ch)
            elif ch == ")":
                d -= 1
                buf.append(ch)
            elif ch == "," and d == 0:
                parts.append("".join(buf))
                buf = []
            else:
                buf.append(ch)
        if buf:
            parts.append("".join(buf))

        for part in parts:
            stripped = part.strip()
            if not stripped:
                continue
            head = stripped.split(None, 1)[0].strip('"`[]').lower()
            if head in {"primary", "foreign", "unique", "check", "constraint", "index", "key"}:
                pk_match = re.match(r"PRIMARY\s+KEY\s*\(([^)]+)\)", stripped, re.IGNORECASE)
                if pk_match:
                    for col in pk_match.group(1).split(","):
                        c = col.strip().strip('"`[]').lower()
                        if c:
                            not_null.add(c)
                continue
            if re.search(r"\bNOT\s+NULL\b|\bPRIMARY\s+KEY\b", stripped, re.IGNORECASE):
                not_null.add(head)
    return not_null


def _line_number(text: str, index: int) -> int:
    return text.count("\n", 0, index) + 1


def _snippet_at(raw_sql: str, line_no: int) -> str:
    lines = raw_sql.splitlines()
    if 1 <= line_no <= len(lines):
        return lines[line_no - 1].strip()
    return ""


def _bare_col(ident: str | None) -> str | None:
    if not ident:
        return None
    col = ident.strip().split(".")[-1].strip('"`[]').lower()
    if col in {"null", "true", "false", "select", "from", "where", "and", "or", "not", "case", "when"}:
        return None
    return col


def _explicit_is_not_null_cols(cleaned_sql: str) -> set[str]:
    found: set[str] = set()
    for m in re.finditer(r"\b((?:[\w\"`]+\.)?[\w\"`]+)\s+IS\s+NOT\s+NULL\b", cleaned_sql, re.IGNORECASE):
        col = _bare_col(m.group(1))
        if col:
            found.add(col)
    return found


def audit_sql(sql: str, filename: str = "<inline>", not_null_cols: set[str] | None = None) -> list[Finding]:
    """Scan a SQL string for 10 three-valued-logic NULL rewrite traps."""
    cleaned = strip_comments_and_strings(sql)
    known_non_null = {c.lower() for c in (not_null_cols or set())}
    guarded_cols = known_non_null | _explicit_is_not_null_cols(cleaned)
    findings: list[Finding] = []

    def add(
        pos: int,
        rule: str,
        severity: str,
        column: str | None,
        message: str,
        counterexample: str,
        safe_rewrite: str,
        allow_suppress: bool = True,
    ) -> None:
        if allow_suppress and column and column in guarded_cols:
            return
        line_no = _line_number(cleaned, pos)
        findings.append(
            Finding(
                file=filename,
                line=line_no,
                rule=rule,
                severity=severity,
                column=column,
                snippet=_snippet_at(sql, line_no),
                message=message,
                counterexample=counterexample,
                safe_rewrite=safe_rewrite,
            )
        )

    # SQLN01: col NOT IN (SELECT ...)
    for m in re.finditer(r"\b((?:[\w\"`]+\.)?[\w\"`]+)\s+NOT\s+IN\s*\(\s*SELECT\b", cleaned, re.IGNORECASE):
        col = _bare_col(m.group(1))
        add(
            m.start(),
            "SQLN01",
            "high",
            col,
            "NOT IN (SELECT ...) returns 0 rows whenever the subquery yields even one NULL.",
            "Outer row x=1 vs subquery {2, NULL}: 1 NOT IN (2, NULL) evaluates to UNKNOWN, returning 0 rows.",
            "Rewrite using NOT EXISTS (SELECT 1 FROM ... WHERE inner_col = outer_col) or filter inner_col IS NOT NULL.",
            allow_suppress=False,
        )

    # SQLN02: col = NULL / col != NULL / col <> NULL
    for m in re.finditer(r"\b((?:[\w\"`]+\.)?[\w\"`]+)\s*(?:=|!=|<>)\s*NULL\b", cleaned, re.IGNORECASE):
        col = _bare_col(m.group(1))
        add(
            m.start(),
            "SQLN02",
            "high",
            col,
            "Comparing a column to NULL with =, !=, or <> always evaluates to UNKNOWN, never TRUE.",
            "Rows {NULL, 1}: WHERE x = NULL returns 0 rows; WHERE x != NULL also returns 0 rows.",
            "Use IS NULL or IS NOT NULL.",
            allow_suppress=False,
        )

    # SQLN03: CASE col WHEN NULL THEN ...
    for m in re.finditer(
        r"\bCASE\s+((?:[\w\"`]+\.)?[\w\"`]+)\s+WHEN\s+NULL\b", cleaned, re.IGNORECASE
    ):
        col = _bare_col(m.group(1))
        add(
            m.start(),
            "SQLN03",
            "high",
            col,
            "Simple CASE x WHEN NULL compares with '=' and therefore never matches NULL.",
            "Row x=NULL: CASE x WHEN NULL THEN 'missing' ELSE 'ok' END returns 'ok' instead of 'missing'.",
            "Use searched CASE: CASE WHEN col IS NULL THEN ... ELSE ... END.",
            allow_suppress=False,
        )

    # SQLN04: col <> val / col != val (excluding NULL literal handled by SQLN02)
    for m in re.finditer(
        r"\b((?:[\w\"`]+\.)?[\w\"`]+)\s*(?:!=|<>)\s*(?!NULL\b)(?:[\w.\"`+-]+|\s+)",
        cleaned,
        re.IGNORECASE,
    ):
        col = _bare_col(m.group(1))
        if col is None:
            continue
        add(
            m.start(),
            "SQLN04",
            "medium",
            col,
            f"Inequality on nullable column '{col}' silently drops rows where {col} IS NULL.",
            f"Rows {{{col}=NULL, {col}=1}}: WHERE {col} <> 1 returns 0 rows instead of keeping the NULL row.",
            f"Use {col} IS DISTINCT FROM <val> (or ({col} <> <val> OR {col} IS NULL)) if NULL rows should match.",
        )

    # SQLN05: NOT (col = ... | col > ... | col < ...)
    for m in re.finditer(
        r"\bNOT\s*\(\s*((?:[\w\"`]+\.)?[\w\"`]+)\s*(?:=|!=|<>|<=|>=|<|>|\bLIKE\b|\bIN\b)",
        cleaned,
        re.IGNORECASE,
    ):
        col = _bare_col(m.group(1))
        if col is None:
            continue
        add(
            m.start(),
            "SQLN05",
            "medium",
            col,
            f"Negating a comparison on nullable column '{col}' keeps UNKNOWN as UNKNOWN and drops NULL rows.",
            f"Row {col}=NULL: NOT ({col} = 1) evaluates to NOT UNKNOWN = UNKNOWN and is filtered out.",
            f"Handle NULL explicitly (e.g., {col} IS NULL OR NOT (...)) or use IS DISTINCT FROM.",
        )

    # SQLN06: col [NOT] BETWEEN a AND b
    for m in re.finditer(
        r"\b((?:[\w\"`]+\.)?[\w\"`]+)\s+(?:NOT\s+)?BETWEEN\s+([\w.\"`+-]+)\s+AND\s+([\w.\"`+-]+)",
        cleaned,
        re.IGNORECASE,
    ):
        col = _bare_col(m.group(1))
        if col is None:
            continue
        low_col = _bare_col(m.group(2))
        high_col = _bare_col(m.group(3))
        if col in guarded_cols and (not low_col or low_col in guarded_cols) and (not high_col or high_col in guarded_cols):
            continue
        add(
            m.start(),
            "SQLN06",
            "medium",
            col,
            f"BETWEEN / NOT BETWEEN on '{col}' produces asymmetric UNKNOWN results when the column or either bound is NULL.",
            f"Row {col}=5 with low=NULL, high=10: 5 BETWEEN NULL AND 10 is UNKNOWN; 5 NOT BETWEEN NULL AND 10 is also UNKNOWN.",
            f"Guard nullable column and bounds explicitly or enforce NOT NULL in DDL.",
            allow_suppress=False,
        )

    # SQLN07: SUM(a + b) or SUM(a - b)
    for m in re.finditer(
        r"\bSUM\s*\(\s*((?:[\w\"`]+\.)?[\w\"`]+)\s*[+-]\s*((?:[\w\"`]+\.)?[\w\"`]+)\s*\)",
        cleaned,
        re.IGNORECASE,
    ):
        c1 = _bare_col(m.group(1))
        c2 = _bare_col(m.group(2))
        if (c1 is None or c1 in guarded_cols) and (c2 is None or c2 in guarded_cols):
            continue
        target = c1 if (c1 and c1 not in guarded_cols) else c2
        add(
            m.start(),
            "SQLN07",
            "high",
            target,
            f"SUM({m.group(1)} +/- {m.group(2)}) drops the entire row whenever either operand is NULL.",
            "Rows (a=10, b=NULL), (a=5, b=2): SUM(a + b) returns 7 while SUM(a) + SUM(b) returns 17.",
            "Wrap nullable terms with COALESCE(col, 0) or sum each column separately (SUM(a) + SUM(b)).",
            allow_suppress=False,
        )

    # SQLN08: COUNT(col)
    for m in re.finditer(r"\bCOUNT\s*\(\s*(?:DISTINCT\s+)?((?:[\w\"`]+\.)?[\w\"`]+)\s*\)", cleaned, re.IGNORECASE):
        col = _bare_col(m.group(1))
        if col is None:
            continue
        add(
            m.start(),
            "SQLN08",
            "low",
            col,
            f"COUNT({col}) skips NULL values and is not interchangeable with COUNT(*) when '{col}' is nullable.",
            f"Rows {{{col}=1, {col}=NULL}}: COUNT({col}) returns 1 while COUNT(*) returns 2.",
            "Use COUNT(*) to count rows, or confirm skipping NULLs is intended.",
        )

    # SQLN09: AVG(col)
    for m in re.finditer(r"\bAVG\s*\(\s*((?:[\w\"`]+\.)?[\w\"`]+)\s*\)", cleaned, re.IGNORECASE):
        col = _bare_col(m.group(1))
        if col is None:
            continue
        add(
            m.start(),
            "SQLN09",
            "low",
            col,
            f"AVG({col}) divides by non-NULL count, not total rows (differs from SUM({col}) / COUNT(*) or AVG(COALESCE({col}, 0))).",
            f"Rows {{{col}=10, {col}=NULL}}: AVG({col}) returns 10.0 while AVG(COALESCE({col}, 0)) returns 5.0.",
            f"Use AVG(COALESCE({col}, 0)) if missing values represent zero, or confirm NULL exclusion is desired.",
        )

    # SQLN10: ORDER BY col [ASC] LIMIT 1 without NULLS LAST
    for m in re.finditer(
        r"\bORDER\s+BY\s+((?:[\w\"`]+\.)?[\w\"`]+)(?:\s+ASC)?\s+LIMIT\s+1\b",
        cleaned,
        re.IGNORECASE,
    ):
        col = _bare_col(m.group(1))
        if col is None:
            continue
        add(
            m.start(),
            "SQLN10",
            "medium",
            col,
            f"ORDER BY {col} ASC LIMIT 1 returns NULL on NULLS FIRST engines (SQLite/MySQL), unlike MIN({col}).",
            f"Rows {{{col}=NULL, {col}=5}}: ORDER BY {col} ASC LIMIT 1 returns NULL in SQLite/MySQL, whereas MIN({col}) returns 5.",
            f"Add WHERE {col} IS NOT NULL, use NULLS LAST, or use MIN({col}).",
        )

    findings.sort(key=lambda f: (f.file, f.line, f.rule))
    return findings


def collect_sql_files(targets: list[str]) -> list[Path]:
    files: list[Path] = []
    for raw in targets:
        p = Path(raw)
        if p.is_file():
            files.append(p)
        elif p.is_dir():
            files.extend(sorted(p.rglob("*.sql")))
        else:
            raise FileNotFoundError(f"Path not found: {raw}")
    return files


def format_text(findings: list[Finding]) -> str:
    if not findings:
        return "OK: 0 SQL NULL rewrite findings."
    lines = [f"Found {len(findings)} SQL NULL rewrite risk(s):"]
    for f in findings:
        col_note = f" [col={f.column}]" if f.column else ""
        lines.append(f"\n{f.file}:{f.line} [{f.rule}] ({f.severity}){col_note}")
        if f.snippet:
            lines.append(f"  SQL:            {f.snippet}")
        lines.append(f"  Risk:           {f.message}")
        lines.append(f"  Counterexample: {f.counterexample}")
        lines.append(f"  Safe rewrite:   {f.safe_rewrite}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit SQL queries for three-valued logic (NULL) rewrite bugs.")
    parser.add_argument("paths", nargs="*", help="SQL files or directories to scan.")
    parser.add_argument("--sql", type=str, default=None, help="Inline SQL query string to audit.")
    parser.add_argument("--schema", action="append", default=[], help="Optional DDL .sql file(s) with NOT NULL constraints.")
    parser.add_argument("--json", action="store_true", help="Emit findings as JSON.")
    args = parser.parse_args(argv)

    if not args.paths and args.sql is None:
        parser.error("Provide at least one SQL path or --sql query.")

    not_null_cols: set[str] = set()
    for schema_path in args.schema:
        not_null_cols |= parse_not_null_columns(Path(schema_path).read_text(encoding="utf-8"))

    all_findings: list[Finding] = []
    if args.sql is not None:
        all_findings.extend(audit_sql(args.sql, "<inline>", not_null_cols))
    for sql_file in collect_sql_files(args.paths):
        content = sql_file.read_text(encoding="utf-8")
        not_null_local = not_null_cols | parse_not_null_columns(content)
        all_findings.extend(audit_sql(content, sql_file.as_posix(), not_null_local))

    if args.json:
        print(json.dumps({"count": len(all_findings), "findings": [asdict(f) for f in all_findings]}, indent=2))
    else:
        print(format_text(all_findings))
    return 1 if all_findings else 0


if __name__ == "__main__":
    raise SystemExit(main())
