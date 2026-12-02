# Contributing to Awesome LLM Apps

Thanks for contributing to **Awesome LLM Apps**. Everything in this repository is Apache-2.0, hand-built, and expected to run cleanly on a fresh checkout.

## Quality Bar

Whether you are contributing an agent app, an MCP integration, or an agent skill, follow these standards (aligned with [`agent_skills/README.md`](agent_skills/README.md)):

### 1. Packaging & Configuration
- **Prefer `pyproject.toml` + `uv`** for new Python apps (`uv sync` / `uv run`). If updating a legacy app with `requirements.txt`, keep pins clean and avoid stdlib-shadowing or abandoned packages. For TypeScript/Node apps, include `package.json` and a lockfile.
- **Ship `.env.example`, never `.env`.** List every required and optional environment variable with safe placeholder values. Never hardcode API keys, tokens, or personal endpoints.
- **Keep models env-configurable.** Read model IDs from environment variables (e.g. `OPENAI_MODEL`, `GEMINI_MODEL`, `ANTHROPIC_MODEL`) with current, supported defaults instead of hardcoded legacy or retired model IDs.

### 2. Engineering & Verification
- **Real code for deterministic work.** Keep parsing, data transforms, validation, and I/O in testable modules rather than cramming everything into prompts or a single UI callback.
- **Deterministic offline tests or evals.** Include unit tests (`pytest` or stdlib `unittest`) with mocked model/network boundaries—or executable evals for skills—so changes can be verified without live API keys.
- **Bounded execution & safety.** Set sensible timeouts, iteration limits, and tool budgets. Never run untrusted shell commands or filesystem writes without explicit approval or sandboxing.

### 3. Repository Hygiene
- **No committed build outputs.** Do not commit `dist/`, `.next/`, `web/build/`, `.build/`, `node_modules/`, `__pycache__/`, sourcemaps, or local cache folders.
- **No >2 MB media binaries.** Keep screenshots compressed and small. For demo videos or large GIFs, embed GitHub release/PR asset URLs in your `README.md` instead of committing raw `.mp4`/`.gif` files to git history.
- **Self-contained folders.** Place new projects in the matching top-level directory (`starter_ai_agents/`, `advanced_ai_agents/`, `rag_tutorials/`, `mcp_ai_agents/`, `voice_ai_agents/`, `always_on_agents/`, `generative_ui_agents/`, `agent_skills/`, etc.) with a clear `README.md` showing exact setup and run commands.

## Contributing an Agent Skill

Agent skills live under `agent_skills/<skill-name>/` and follow the [agentskills.io](https://agentskills.io) spec plus our stricter repo bar in [`agent_skills/README.md`](agent_skills/README.md):

1. Include `SKILL.md` with valid YAML frontmatter (`name`, `description`, `license: Apache-2.0`, `metadata` with `author`/`version`/`source`, and `compatibility` declaring any network access).
2. Bundle real `scripts/` and/or `references/`—text-only prompt dumps do not pass strict lint.
3. Add deterministic tests and trigger cases under `agent_skills/evals/<skill-name>/`.
4. Update `agent_skills/registry.json`, `agent_skills/README.md`, and the root `README.md` Agent Skills section.
5. Run the full skill verification suite before opening a PR:

```bash
python3 agent_skills/evals/tools/skill_lint.py agent_skills/<skill-name> --strict
python3 agent_skills/evals/tools/skill_scanner.py agent_skills
python3 agent_skills/evals/tools/run_trigger_evals.py
python3 agent_skills/evals/tools/registry_lint.py --check
python3 agent_skills/evals/<skill-name>/test_*.py
```

## Pull Request Checklist

Before opening your PR:
- [ ] App or skill lives in the right directory with a clear `README.md` and `.env.example` (if keys are needed).
- [ ] Dependencies use `pyproject.toml` + `uv` (or clean manifest) and install cleanly on a fresh environment.
- [ ] Model IDs are env-configurable with current defaults (no deprecated/retired model strings).
- [ ] Deterministic offline unit tests or skill evals are included and pass locally.
- [ ] No secrets, `.env` files, build artifacts, or >2 MB media binaries are committed.
- [ ] Relevant `README.md` index (and `agent_skills/registry.json` for skills) is updated.
