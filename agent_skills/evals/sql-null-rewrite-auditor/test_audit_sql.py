#!/usr/bin/env python3
# Copyright 2026 Zuhal Karadavut
# SPDX-License-Identifier: Apache-2.0
"""Deterministic tests for sql-null-rewrite-auditor, including live sqlite3 counterexample proofs."""

from __future__ import annotations

import importlib.util
import json
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "sql-null-rewrite-auditor" / "scripts" / "audit_sql.py"


def _load_mod():
    spec = importlib.util.spec_from_file_location("audit_sql", SCRIPT)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def test_all_ten_rules_fire() -> None:
    mod = _load_mod()
    cases = [
        ("SQLN01", "SELECT id FROM orders WHERE user_id NOT IN (SELECT id FROM blocked)"),
        ("SQLN02", "SELECT id FROM users WHERE deleted_at = NULL"),
        ("SQLN03", "SELECT CASE status WHEN NULL THEN 'missing' ELSE status END FROM jobs"),
        ("SQLN04", "SELECT id FROM jobs WHERE status <> 'cancelled'"),
        ("SQLN05", "SELECT id FROM scores WHERE NOT (points >= 50)"),
        ("SQLN06", "SELECT id FROM items WHERE price NOT BETWEEN min_p AND max_p"),
        ("SQLN07", "SELECT SUM(price + tax) FROM invoices"),
        ("SQLN08", "SELECT COUNT(email) FROM users"),
        ("SQLN09", "SELECT AVG(discount) FROM orders"),
        ("SQLN10", "SELECT price FROM items ORDER BY price ASC LIMIT 1"),
    ]
    for expected_rule, query in cases:
        found = {f.rule for f in mod.audit_sql(query)}
        assert expected_rule in found, f"Expected {expected_rule} for {query!r}, got {found}"


def test_comments_and_strings_do_not_false_positive() -> None:
    mod = _load_mod()
    sql = """
    -- Do not write col NOT IN (SELECT id FROM blocked) or col = NULL here
    /* CASE x WHEN NULL THEN 1 END; SUM(a + b); ORDER BY x ASC LIMIT 1 */
    SELECT 'col != NULL and COUNT(email)' AS note FROM users WHERE email IS NOT NULL;
    """
    findings = mod.audit_sql(sql)
    assert findings == [], f"Unexpected findings in comments/strings: {findings}"


def test_schema_not_null_and_explicit_guard_suppress_safe_columns() -> None:
    mod = _load_mod()
    ddl = """
    CREATE TABLE invoices (
        id INTEGER PRIMARY KEY,
        price INTEGER NOT NULL,
        tax INTEGER NOT NULL,
        notes TEXT
    );
    """
    nn = mod.parse_not_null_columns(ddl)
    assert {"id", "price", "tax"} <= nn
    assert "notes" not in nn

    # Proven NOT NULL columns should not trigger SQLN04/SQLN07/SQLN08/SQLN09/SQLN10.
    safe_sql = """
    SELECT COUNT(price), AVG(price), SUM(price + tax)
    FROM invoices
    WHERE price <> 0
    ORDER BY price ASC LIMIT 1;
    """
    assert mod.audit_sql(safe_sql, not_null_cols=nn) == []

    # Nullable column `notes` still triggers SQLN04 unless guarded with IS NOT NULL.
    assert {f.rule for f in mod.audit_sql("SELECT id FROM invoices WHERE notes <> 'x'", not_null_cols=nn)} == {"SQLN04"}
    assert mod.audit_sql("SELECT id FROM invoices WHERE notes IS NOT NULL AND notes <> 'x'", not_null_cols=nn) == []

    # SQLN01/02/03 stay flagged even if outer column is NOT NULL (subquery/literal NULL still breaks!).
    assert "SQLN01" in {
        f.rule for f in mod.audit_sql("SELECT id FROM invoices WHERE id NOT IN (SELECT ref_id FROM bad)", not_null_cols=nn)
    }


def test_sqlite3_live_counterexamples_confirm_divergence() -> None:
    """Prove directly in SQLite3 that the flagged patterns diverge from naive 2-valued expectations."""
    con = sqlite3.connect(":memory:")
    cur = con.cursor()
    cur.execute("CREATE TABLE t (x INTEGER, y INTEGER)")
    cur.executemany("INSERT INTO t VALUES (?, ?)", [(10, None), (5, 2)])
    cur.execute("CREATE TABLE b (id INTEGER)")
    cur.executemany("INSERT INTO b VALUES (?)", [(99,), (None,)])

    # SQLN01: NOT IN returns 0 rows when subquery contains NULL, while NOT EXISTS returns 2.
    assert cur.execute("SELECT x FROM t WHERE x NOT IN (SELECT id FROM b)").fetchall() == []
    assert len(cur.execute("SELECT x FROM t WHERE NOT EXISTS (SELECT 1 FROM b WHERE b.id = t.x)").fetchall()) == 2

    # SQLN03: CASE y WHEN NULL never matches.
    assert cur.execute("SELECT CASE y WHEN NULL THEN 'missing' ELSE 'ok' END FROM t WHERE x = 10").fetchone() == ("ok",)
    assert cur.execute("SELECT CASE WHEN y IS NULL THEN 'missing' ELSE 'ok' END FROM t WHERE x = 10").fetchone() == ("missing",)

    # SQLN07: SUM(x + y) drops (10, NULL) -> 7 instead of SUM(x) + SUM(y) -> 17.
    assert cur.execute("SELECT SUM(x + y), SUM(x) + SUM(y) FROM t").fetchone() == (7, 17)

    # SQLN10: ORDER BY y ASC LIMIT 1 returns NULL, whereas MIN(y) returns 2.
    assert cur.execute("SELECT y FROM t ORDER BY y ASC LIMIT 1").fetchone() == (None,)
    assert cur.execute("SELECT MIN(y) FROM t").fetchone() == (2,)
    con.close()


def test_cli_json_and_exit_codes() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        schema = tmp / "schema.sql"
        query = tmp / "q.sql"
        schema.write_text("CREATE TABLE users (id INT PRIMARY KEY, role TEXT);\n", encoding="utf-8")
        query.write_text("SELECT id FROM users WHERE role <> 'admin';\n", encoding="utf-8")

        proc = subprocess.run(
            [sys.executable, str(SCRIPT), str(query), "--schema", str(schema), "--json"],
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 1
        data = json.loads(proc.stdout)
        assert data["count"] == 1
        assert data["findings"][0]["rule"] == "SQLN04"
        assert data["findings"][0]["line"] == 1

        clean = subprocess.run(
            [sys.executable, str(SCRIPT), "--sql", "SELECT id FROM users WHERE id <> 1", "--schema", str(schema)],
            capture_output=True,
            text=True,
            check=False,
        )
        assert clean.returncode == 0
        assert "0 SQL NULL rewrite findings" in clean.stdout


if __name__ == "__main__":
    test_all_ten_rules_fire()
    test_comments_and_strings_do_not_false_positive()
    test_schema_not_null_and_explicit_guard_suppress_safe_columns()
    test_sqlite3_live_counterexamples_confirm_divergence()
    test_cli_json_and_exit_codes()
    print("PASS: all 5 sql-null-rewrite-auditor deterministic tests passed.")
