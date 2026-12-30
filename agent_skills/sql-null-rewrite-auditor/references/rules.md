# SQL Three-Valued Logic Rewrite Reference

SQL evaluates predicates in Kleene three-valued logic (`TRUE`, `FALSE`, `UNKNOWN`).
A `WHERE` or `HAVING` filter keeps only rows where the predicate evaluates to
`TRUE`; both `FALSE` and `UNKNOWN` are discarded.

## Three-Valued Truth Table

| `A` | `B` | `NOT A` | `A AND B` | `A OR B` |
|---|---|---|---|---|
| `TRUE` | `TRUE` | `FALSE` | `TRUE` | `TRUE` |
| `TRUE` | `UNKNOWN` | `FALSE` | `UNKNOWN` | `TRUE` |
| `FALSE` | `UNKNOWN` | `TRUE` | `FALSE` | `UNKNOWN` |
| `UNKNOWN` | `UNKNOWN` | `UNKNOWN` | `UNKNOWN` | `UNKNOWN` |

## Rule-by-Rule Counterexamples and Safe Rewrites

### `SQLN01`: `col NOT IN (SELECT ...)`
- **Why it breaks:** `x NOT IN (a, b)` expands to `x <> a AND x <> b`. If `b` is
  `NULL`, `x <> NULL` is `UNKNOWN`, so `TRUE AND UNKNOWN` is `UNKNOWN` and the
  entire `WHERE` clause returns zero rows.
- **Safe rewrite:** Use `NOT EXISTS (SELECT 1 FROM t2 WHERE t2.id = t1.id)` or
  ensure the subquery filters `WHERE id IS NOT NULL`.

### `SQLN02`: `col = NULL`, `col != NULL`, `col <> NULL`
- **Why it breaks:** Any standard comparison operator with `NULL` yields `UNKNOWN`.
- **Safe rewrite:** Use `col IS NULL` or `col IS NOT NULL`.

### `SQLN03`: `CASE col WHEN NULL THEN ...`
- **Why it breaks:** Simple `CASE` compares `col = NULL`, which is always `UNKNOWN`.
- **Safe rewrite:** Use searched `CASE WHEN col IS NULL THEN ... ELSE ... END`.

### `SQLN04`: `col <> val` / `col != val`
- **Why it breaks:** Developers often treat `status <> 'cancelled'` as "all active
  rows", silently dropping rows where `status IS NULL`.
- **Safe rewrite:** `status IS DISTINCT FROM 'cancelled'` (standard SQL / PostgreSQL / DuckDB / SQLite 3.39+) or `(status <> 'cancelled' OR status IS NULL)`.

### `SQLN05`: `NOT (predicate)`
- **Why it breaks:** `NOT (score >= 50)` is `UNKNOWN` when `score IS NULL`, so
  `WHERE score >= 50` and `WHERE NOT (score >= 50)` do not partition the table.
- **Safe rewrite:** Add `OR score IS NULL` when missing values belong in the negated bucket.

### `SQLN06`: `col BETWEEN a AND b` / `NOT BETWEEN`
- **Why it breaks:** `5 BETWEEN NULL AND 10` is `UNKNOWN`, and `5 NOT BETWEEN NULL AND 10` is also `UNKNOWN` (`5 < NULL OR 5 > 10` = `UNKNOWN OR FALSE` = `UNKNOWN`).
- **Safe rewrite:** Enforce `NOT NULL` on the column and bounds or handle `NULL` bounds explicitly.

### `SQLN07`: `SUM(a + b)` vs `SUM(a) + SUM(b)`
- **Why it breaks:** Arithmetic with `NULL` produces `NULL`. On rows `(10, NULL)` and `(5, 2)`, `SUM(a + b)` ignores the first row (`7`), while `SUM(a) + SUM(b)` sums non-nulls per column (`17`).
- **Safe rewrite:** `SUM(COALESCE(a, 0) + COALESCE(b, 0))` or `COALESCE(SUM(a), 0) + COALESCE(SUM(b), 0)`.

### `SQLN08`: `COUNT(col)` vs `COUNT(*)`
- **Why it breaks:** `COUNT(col)` skips rows where `col IS NULL`.
- **Safe rewrite:** Use `COUNT(*)` when counting rows; keep `COUNT(col)` only when explicitly counting non-null entries.

### `SQLN09`: `AVG(col)` vs `SUM(col) / COUNT(*)`
- **Why it breaks:** `AVG(col)` divides by `COUNT(col)`, not `COUNT(*)`.
- **Safe rewrite:** `AVG(COALESCE(col, 0))` if `NULL` means zero; otherwise document that `NULL`s are excluded from the denominator.

### `SQLN10`: `ORDER BY col ASC LIMIT 1` vs `MIN(col)`
- **Why it breaks:** SQLite and MySQL sort `NULL` first on `ASC`, so `ORDER BY col ASC LIMIT 1` returns `NULL` whenever any row is `NULL`, whereas `MIN(col)` skips `NULL`.
- **Safe rewrite:** Add `WHERE col IS NOT NULL`, specify `ORDER BY col ASC NULLS LAST LIMIT 1`, or use `MIN(col)`.

## Formal Verification Source

Machine-checked Lean 4 soundness and counterexample proofs for these rewrite rules are maintained at [zuhalsicim/sql-rewrite-scorecard](https://github.com/zuhalsicim/sql-rewrite-scorecard).
