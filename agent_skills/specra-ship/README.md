# 🚢 Specra-Ship

Deterministic pre-ship workflow gate for coding agents (`v1.8.0`). Validates `PLAN.md` completeness, enforces `Target Files` scope checks against modified and untracked git files, blocks leaked secrets, high-entropy credentials, and `.env` files, checks protected paths and blast-radius deletions, flags leftover debug markers, and optionally runs a local verification command before shipping.

Runs entirely offline using the **Python 3.11+ standard library** and `git` CLI—zero external packages and zero network calls.

## Install

```bash
npx skills add https://github.com/Shubhamsaboo/awesome-llm-apps/tree/main/agent_skills/specra-ship
```

## Run

Ask the agent:

> Implement this feature using specra-ship and run the plan, scope, and pre-ship gates before finishing.

Or invoke the deterministic script directly:

```bash
# Bootstrap .specra/config.json and .gitignore
python3 scripts/audit_workflow.py --init

# Validate PLAN.md
python3 scripts/audit_workflow.py --plan PLAN.md

# Enforce Target Files scope and pre-ship checks together as JSON
python3 scripts/audit_workflow.py --all --plan PLAN.md --json
```

See [`SKILL.md`](SKILL.md) for the full flag list (`--allow-tests`, `--strict`, `--verify-cmd`, `--skip-verify-cmd`, `--allow-protected`, `--allow-blast-radius`, `--install-git-hook`, `--uninstall-git-hook`, `--cleanup`, `--dry-run`) and failure-recovery loops.

## Safety Note

`audit_workflow.py` makes no network requests and touches only local repository files and `.specra/` metadata. When `--verify-cmd` is passed (or `verify_cmd` is set in `.specra/config.json`), it intentionally executes that local shell command—review `.specra/config.json` in untrusted repositories or pass `--skip-verify-cmd`.

## Full Specra Suite

This skill is ported from [`yousefkiamozafari/specra`](https://github.com/yousefkiamozafari/specra) (`v1.8.0`). For the complete engineering workflow, see the companion skills in the full repository:

- [`specra-ship`](https://github.com/yousefkiamozafari/specra/tree/main/skills/specra-ship) — Plan, scope, secret, protected-path, blast-radius, and pre-ship gate
- [`specra-debug`](https://github.com/yousefkiamozafari/specra/tree/main/skills/specra-debug) — Root-cause debugging loop with 2-attempt circuit breaker, safe git checkpoints/rollback, and proof-of-fix closure
- [`specra-handoff`](https://github.com/yousefkiamozafari/specra/tree/main/skills/specra-handoff) — Cross-skill `HANDOFF.md` snapshot generator with token budgets and validation
- [`examples/github-actions/specra-pr-guard.yml`](https://github.com/yousefkiamozafari/specra/blob/main/examples/github-actions/specra-pr-guard.yml) — Example CI workflow

## Files

- `SKILL.md` — Agent contract, trigger boundaries, failure-recovery loops, and CLI reference
- `scripts/audit_workflow.py` — Deterministic Python 3.11+ stdlib workflow gate
- `templates/plan-template.md` — Five-section `PLAN.md` starter template
