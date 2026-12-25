---
name: specra-ship
description: >-
  Deterministic pre-ship workflow gate for code edits: validates PLAN.md
  against required sections and placeholders, enforces strict Target Files
  scope checks against modified and untracked git files, blocks leaked
  secrets, high-entropy credentials, and .env files, checks protected paths
  and blast-radius line deletions, flags debug leftovers, and runs an
  optional verification command. Use when implementing features, fixing bugs,
  refactoring, running a pre-ship gate, or verifying PLAN.md before
  committing. Runs locally and offline; not for conceptual Q&A, read-only
  explanations, or single-line typo fixes.
license: Apache-2.0
compatibility: >-
  Requires Python 3.11+ (standard library only) and git CLI. Runs entirely
  locally with no network access; optional --verify-cmd executes a
  user-configured local shell command.
metadata:
  author: "yousefkiamozafari"
  version: "1.8.0"
  source: "https://github.com/yousefkiamozafari/specra"
---

# Specra-Ship

Ship verified, scoped code changes with zero blind edits, zero scope drift, and zero leaked secrets or debug leftovers.

## Trigger vs. Non-Trigger

| Activate `specra-ship` | Stay Silent (Do NOT Activate) |
| --- | --- |
| Implementing a new feature or endpoint | Answering conceptual or architecture Q&A |
| Fixing a bug or regression in source code | Reading or explaining existing code without edits |
| Refactoring or updating config/scripts | Simple formatting or typo questions in chat |
| Multi-file edits or interface changes | Running read-only git status or log lookups |

## Skill-Relative Path Resolution

Resolve `<skill_dir>` as the directory containing this `SKILL.md` file. **Never** assume `./scripts/` exists in the user's project root.

- **macOS / Linux (`bash` / `zsh`):**
  ```bash
  SKILL_DIR="/path/to/skills/specra-ship"
  python3 "$SKILL_DIR/scripts/audit_workflow.py" --plan PLAN.md
  ```
- **Windows (`PowerShell`):**
  ```powershell
  $SkillDir = "C:/path/to/skills/specra-ship"
  python "$SkillDir/scripts/audit_workflow.py" --plan PLAN.md
  ```

## Step 1: Complexity Gate

- **Trivial Change (Fast Path):** Single-file, localized edit under 20 lines with zero interface, schema, or architectural risk (e.g., fixing a typo in a log message, adjusting a constant). Skip `PLAN.md`, inspect the target file first, apply the minimal edit, run relevant tests, and run `--pre-ship`.
- **Standard / Complex Change (Full Loop):** Any feature, bugfix, multi-file edit, new test file, or public API change. You **must** execute Steps 2–4 in full.

## Step 2: Minimal Plan & Validation

1. **Inspect target files first.** Blind edits to unread files are strictly forbidden.
2. Draft `PLAN.md` in the project root from [templates/plan-template.md](templates/plan-template.md) with all five required sections: `Objective`, `Target Files`, `Tasks`, `Verification`, and `Acceptance Criteria`.
3. Validate `PLAN.md` before writing implementation code:
   ```bash
   python <skill_dir>/scripts/audit_workflow.py --plan PLAN.md
   ```
   - **If exit code is `1`:** Read the line-level diagnostics (missing sections or placeholders such as `TODO`, `TBD`, `FIXME`, `implement logic here`, `...`), fix `PLAN.md`, and re-run `--plan` until it exits `0`.

## Step 3: Test-First Execution

1. Write or update automated tests covering the intended behavior and edge cases.
2. Implement the minimal code change required to satisfy the tests.
3. Execute the test suite after your final edit and observe all targeted tests passing. Never claim tests pass from memory or prior runs.

## Step 4: Scope & Pre-Ship Gate

Run both deterministic gates (or `--all` for a unified plan + scope + pre-ship pass):

```bash
python <skill_dir>/scripts/audit_workflow.py --scope-check --plan PLAN.md
python <skill_dir>/scripts/audit_workflow.py --pre-ship
# Or run all three gates together (supports --json for CI/hooks; --format json kept as alias):
python <skill_dir>/scripts/audit_workflow.py --all --plan PLAN.md --json
```

Optional flags when appropriate:
- `--init` (`--force`, `--install-git-hook`): Bootstraps `.specra/config.json` with auto-detected `verify_cmd`, `protected_paths`, `secret_allowlist_paths`, `secret_allowlist_patterns`, and `max_deleted_lines`, and ensures `.specra/` is in `.gitignore`.
- `--allow-tests`: Permits newly added test files during `--scope-check` even if omitted from `Target Files` (which also supports globs like `src/auth/*.py` and directory prefixes like `tests/`).
- `--strict`: Causes `--pre-ship` to exit `1` on any debug warning (`TODO`, `FIXME`, `XXX`, `HACK`, `debugger`, or production `print(` / `console.log(`).
- `--verify-cmd "<cmd>"` / `--skip-verify-cmd`: Runs your test/linter command (or `verify_cmd` from `.specra/config.json`) during `--pre-ship`/`--all`.
- `--allow-protected` / `--allow-blast-radius`: Explicit bypasses when intentionally modifying protected paths or exceeding `max_deleted_lines`.
- `--json` (alias `--format json`): Emits structured `{"skill", "status", "exit_code", "next_action", "suppressed_secrets", "checks", "errors", "warnings"}` JSON output. Non-zero exits also print `Next Action:` hints in text mode.
- `--install-git-hook` / `--uninstall-git-hook`: Idempotently installs or removes a cross-platform `pre-commit` hook running `--pre-ship`.
- `--cleanup` (with `--dry-run`): Safely removes completed `PLAN.md` / `HANDOFF.md` artifacts (root or `.specra/`) without touching source files.
- `.specra/**` internal artifacts are automatically excluded from scope drift, and `--plan` resolves `./PLAN.md` or `.specra/PLAN.md` when omitted.

### Mandatory Failure-Recovery Loops (Exit Code `1`)

1. **Scope Drift (`--scope-check` exits `1`):**
   - Inspect every unlisted file reported in stderr.
   - Either revert the unintended modification (`git checkout -- <file>`) or, if the change is genuinely required, add the file to `Target Files` in `PLAN.md` with justification and re-run `--scope-check` until it exits `0`.
2. **Secret Detected (`--pre-ship` exits `1`):**
   - Remove the real credential or token immediately and rotate it if already committed.
   - If the flagged line is an intentional test fixture or regex pattern, append `# specra:ignore-secret` (or `audit: allow-secret`) on that exact line and re-run `--pre-ship` until it exits `0`.
3. **Debug Marker Warning (`--pre-ship --strict` exits `1`):**
   - Remove leftover `debugger`, `TODO`, `FIXME`, `XXX`, `HACK`, and production `print(` / `console.log(` statements, then re-run `--pre-ship --strict` until it exits `0`.

## Anti-Rationalization Rules

| Excuse | Required Behavior |
| --- | --- |
| "This change is small enough to skip tests." | Only <20-line single-file trivial edits skip `PLAN.md`; tests and `--pre-ship` still run. |
| "I already visually checked the diff." | Visual inspection is not a gate. Execute `--scope-check` and `--pre-ship`. |
| "I'll clean up debug logs later." | Remove debug markers before concluding; never ship them to the user. |
| "The script failed only because of a test fixture." | Add `# specra:ignore-secret` (or `audit: allow-secret`) on the fixture line, or configure `secret_allowlist_paths`, and re-run to verify exit `0`. |

## Full Specra Suite

`specra-ship` (v1.8.0) is part of the full [Specra](https://github.com/yousefkiamozafari/specra) workflow suite, alongside:

- [`specra-debug`](https://github.com/yousefkiamozafari/specra/tree/main/skills/specra-debug) — Root-cause debugging loop with a 2-attempt circuit breaker, non-destructive git checkpoints/rollback, and proof-of-fix closure.
- [`specra-handoff`](https://github.com/yousefkiamozafari/specra/tree/main/skills/specra-handoff) — Cross-skill `HANDOFF.md` snapshot generator with token budgets and completeness validation.
- [Upstream `specra-ship`](https://github.com/yousefkiamozafari/specra/tree/main/skills/specra-ship) & [PR guard example](https://github.com/yousefkiamozafari/specra/blob/main/examples/github-actions/specra-pr-guard.yml).

## Files

- `scripts/audit_workflow.py`: zero-dependency Python 3.11+ stdlib CLI for `--init`, `--plan`, `--scope-check`, `--pre-ship`, `--all`, `--install-git-hook`, `--uninstall-git-hook`, and `--cleanup`
- `templates/plan-template.md`: five-section `PLAN.md` template validated by `--plan`
