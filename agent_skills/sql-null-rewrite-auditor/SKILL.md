---
name: sql-null-rewrite-auditor
description: >
  Audits SQL queries, migrations, and refactored WHERE/aggregate clauses for
  three-valued logic (NULL) bugs where a seemingly equivalent rewrite silently
  changes query results when a column can be NULL. Runs a deterministic Python
  checker over SQL files or inline queries, respects NOT NULL DDL constraints,
  and prints concrete two-row counterexamples for unsafe NOT IN subqueries,
  unequal filters, negated predicates, CASE col WHEN NULL, SUM(a + b),
  COUNT(col), AVG(col), and ORDER BY LIMIT 1 traps. Use when reviewing SQL
  queries, auditing SQL rewrites, refactoring SQL migrations, checking nullable
  columns, or when the user asks to check SQL for NULL safety or three-valued
  logic bugs.
license: Apache-2.0
metadata:
  author: zuhalsicim
  version: "1.0.0"
  source: https://github.com/zuhalsicim/sql-rewrite-scorecard
compatibility: Python 3 stdlib only, offline, no network access. Reads local SQL files and optional DDL schema files passed on the command line.
---

# SQL NULL Rewrite Auditor

SQL uses three-valued logic (`TRUE`, `FALSE`, `UNKNOWN`), not two-valued Boolean
logic. Rewrites that are identities on non-null integers silently drop rows,
return empty sets, or shift aggregates as soon as one nullable column holds
`NULL`.

This skill runs `scripts/audit_sql.py` over SQL files, directories, or inline
queries before shipping a migration, ORM change, or query refactor, and pairs
every finding with a concrete two-row counterexample.

## Workflow

1. Run the deterministic auditor on target SQL files (pass `--schema` whenever
   DDL `CREATE TABLE` files are available so proven `NOT NULL` columns are not
   flagged):

   ```bash
   python3 scripts/audit_sql.py path/to/queries.sql --schema path/to/schema.sql
   ```

   For an inline query or machine-readable report:

   ```bash
   python3 scripts/audit_sql.py --sql "SELECT * FROM orders WHERE user_id NOT IN (SELECT id FROM blocked)" --json
   ```

2. Review every reported rule ID (`SQLN01` through `SQLN10`) against the table
   schema and business intent. Consult `references/rules.md` for the exact
   three-valued truth behavior and safe replacement pattern for each rule.

3. Confirm column nullability before dismissing a warning:
   - If the column is enforced `NOT NULL` in DDL (or explicitly filtered with
     `col IS NOT NULL` in the same scope), note the constraint clearly.
   - If the column can be `NULL`, rewrite the query using the safe pattern
     (`NOT EXISTS`, `IS DISTINCT FROM`, `IS NULL`, searched `CASE WHEN`, or
     explicit `COALESCE`) and re-run `scripts/audit_sql.py` to confirm zero
     remaining findings.

4. Report findings concisely with `file:line`, rule ID, the exact risky SQL
   snippet, the two-row counterexample showing how `NULL` changes the result,
   and the concrete safe rewrite.

## Rules Checked

| Rule | Pattern | Failure Mode Under `NULL` |
|---|---|---|
| `SQLN01` | `col NOT IN (SELECT ...)` | One `NULL` in subquery forces entire predicate to `UNKNOWN` (0 rows returned) |
| `SQLN02` | `col = NULL` / `col != NULL` / `col <> NULL` | Equality/inequality against `NULL` is always `UNKNOWN`, never `TRUE` |
| `SQLN03` | `CASE col WHEN NULL THEN ...` | Simple `CASE` compares via `=`, so `WHEN NULL` branch is unreachable |
| `SQLN04` | `col <> val` / `col != val` | Silently excludes rows where `col IS NULL` |
| `SQLN05` | `NOT (expr)` in `WHERE` / `HAVING` | `NOT UNKNOWN` remains `UNKNOWN`, dropping `NULL` rows |
| `SQLN06` | `col BETWEEN a AND b` / `NOT BETWEEN` | `NULL` bounds or column evaluate to `UNKNOWN` and flip expectations |
| `SQLN07` | `SUM(a + b)` / `SUM(a - b)` | Row `(10, NULL)` turns `a + b` into `NULL`, dropping `10` from the sum |
| `SQLN08` | `COUNT(col)` | Counts non-null values only; diverges from `COUNT(*)` when `col` is nullable |
| `SQLN09` | `AVG(col)` | Divides by non-null count, not total rows (`SUM(col) / COUNT(*)`) |
| `SQLN10` | `ORDER BY col ASC LIMIT 1` | Returns `NULL` on engines sorting `NULLS FIRST` (SQLite/MySQL), unlike `MIN(col)` |

## Scope Limits

- The checker parses SQL lexically (stripping `--` line comments, `/* ... */`
  block comments, and single-quoted string literals) rather than running a full
  dialect-specific query planner.
- Schema suppression recognizes single-column `NOT NULL` and `PRIMARY KEY`
  constraints inside `CREATE TABLE` statements; table-level `CHECK (col IS NOT NULL)`
  or ORM-only validators should still be verified manually.
- Full constructive Lean 4 formal proofs for SQL three-valued logic rewrite
  soundness and five-engine differential fuzzing live in
  [sql-rewrite-scorecard](https://github.com/zuhalsicim/sql-rewrite-scorecard).
