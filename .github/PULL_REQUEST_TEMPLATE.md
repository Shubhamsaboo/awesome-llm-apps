## Summary

<!-- Briefly describe what this PR adds, fixes, or improves and why. -->

## Type of Change

- [ ] New agent app / RAG / MCP template
- [ ] New or updated agent skill (`agent_skills/`)
- [ ] Bug fix or dependency/model modernization
- [ ] Docs, CI, or repo hygiene

## How It Was Tested

<!-- List the exact commands you ran (tests, linters, evals, or local smoke run). -->

```bash
# e.g. uv run pytest / python3 agent_skills/evals/tools/registry_lint.py --check
```

## Checklist

- [ ] No secrets, API keys, or `.env` files committed (`.env.example` included where needed)
- [ ] Model IDs are env-configurable with current defaults (no hardcoded retired models)
- [ ] Dependencies are cleanly specified (`pyproject.toml` + `uv` preferred for new Python apps)
- [ ] Deterministic offline tests or skill evals added/updated and passing
- [ ] No committed build outputs (`dist/`, `.next/`, `web/build/`, sourcemaps) or >2 MB media binaries
- [ ] Updated relevant `README.md` (and `agent_skills/registry.json` if adding/updating a skill)
