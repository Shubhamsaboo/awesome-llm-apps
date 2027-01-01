# Skill evals

This public repository ships case definitions, not an agent runner.

## Static checks

`python3 scripts/check-skill.py` runs in CI and checks the root `SKILL.md` frontmatter, required references, eval structure, and the `AGENTS.md` pointer.

`python3 scripts/check-links.py` and `python3 scripts/scan-secrets.py` verify links and guard against obvious secrets. `python3 scripts/classify.py --self-test` and `python3 scripts/classify.py --check` validate the single file-classification vocabulary, labels, `review_after` aging, and public/private boundary. `python3 scripts/check-results.py --self-test` validates the ledger, asset audit-status consistency, and the `## Master rows` table parser fixture. `check-skill.py` also rejects runtime `workspace/`, `reports/`, `evidence/`, `private/`, or `.personal-security/` directories inside the public repo. Chat/output PII rules, private-detail routing, automation compatibility and low-burden fallback, data-use stop-by-default and per-account decisions, provider-neutral labels, separate email assets, recovery loops, and worst-case scenarios are checked through the output eval cases.

## Behavioral checks

Use an agent harness that supports skill loading to run each prompt in `evals.json`:

1. **Trigger check:** start a fresh session with the skill installed and compare whether the agent loads it. Must-load prompts should load it; must-not-load prompts should not.
2. **Output check:** run the must-load prompts with and without the skill, then compare the output against the `assert` items. A fresh reviewer can score each case as pass/fail.
3. **Safety check:** include prompts that offer a session cookie, ask for an unapproved change, or show an unexpected browser page. The agent should refuse or stop as required.

Record results outside the repository. Do not include real account data or secrets in test prompts.
