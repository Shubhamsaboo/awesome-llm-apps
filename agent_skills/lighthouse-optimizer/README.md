# ⚡ Lighthouse Optimizer

Closed-loop Google Lighthouse and PageSpeed Insights optimization skill for Claude Code, Codex, Cursor, and any [SKILL.md](https://agentskills.io)-compatible agent.

- **Upstream repository:** [M-Alaa-Shanwani/lighthouse-optimizer](https://github.com/M-Alaa-Shanwani/lighthouse-optimizer) (MIT License; contributed here under Apache-2.0)
- **Bundled helper:** `scripts/audit.mjs` (zero external npm dependencies, requires Node.js 22+)
- **References:** `references/measurement.md` and `references/remediation.md`

## What it does

- Runs or ingests multi-run **mobile** and **desktop** Lighthouse CLI or PageSpeed Insights v5 JSON reports.
- Computes median, minimum, and maximum scores across every returned category (**Performance**, **Accessibility**, **Best Practices**, **SEO**, plus additional categories).
- Detects mismatched URLs, throttling profiles, or tool versions between before/after runs.
- Redacts raw URLs and query credentials in output summaries via deterministic hashes unless verbose output is requested.
- Guides source-level fixes and post-edit visual, keyboard, and hydration verification.

## Install

```bash
npx skills add https://github.com/Shubhamsaboo/awesome-llm-apps/tree/main/agent_skills/lighthouse-optimizer
```

## Quick offline test

```bash
python3 agent_skills/evals/lighthouse-optimizer/test_lighthouse_optimizer.py
```
