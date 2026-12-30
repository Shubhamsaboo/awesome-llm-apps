# SQL NULL Rewrite Auditor

A zero-dependency, offline agent skill that scans SQL queries and migrations for three-valued logic (`NULL`) rewrite traps and prints concrete two-row counterexamples.

## Install

```bash
npx skills add https://github.com/Shubhamsaboo/awesome-llm-apps/tree/main/agent_skills/sql-null-rewrite-auditor
```

## Quick Run

```bash
python3 scripts/audit_sql.py --sql "SELECT * FROM users WHERE org_id NOT IN (SELECT id FROM suspended_orgs)"
```

With a DDL schema file so proven `NOT NULL` columns are suppressed:

```bash
python3 scripts/audit_sql.py queries.sql --schema schema.sql --json
```

## Background

The ten rules and counterexamples in this skill are distilled from the constructive Lean 4 three-valued SQL rewrite formalization and five-engine fuzzing suite in [zuhalsicim/sql-rewrite-scorecard](https://github.com/zuhalsicim/sql-rewrite-scorecard).
