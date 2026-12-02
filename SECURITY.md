# Security Policy

## Reporting a Vulnerability

If you discover a security vulnerability in any app, agent skill, or workflow in `awesome-llm-apps`, **please do not open a public GitHub issue.**

Instead, report it privately via [GitHub Security Advisories](https://github.com/Shubhamsaboo/awesome-llm-apps/security/advisories/new) with:

- The affected directory or file path(s)
- A clear description of the vulnerability and potential impact
- Minimal reproduction steps or proof of concept
- Any suggested remediation or mitigation

We aim to acknowledge reports within 72 hours and coordinate a fix before public disclosure.

## Security Expectations for Contributors & Users

### Secrets & Credentials
- **Never commit secrets.** Do not commit `.env` files, API keys, OAuth tokens, service-account JSONs, or private keys. Always ship `.env.example` with placeholder values.
- If a credential is accidentally committed, revoke and rotate it immediately—git history is public even after a force-push or revert.

### Tool Execution & Sandboxing
- **Treat agents and skills as executable software.** Agent skills run with your coding agent's permissions (shell, filesystem, environment). Read `SKILL.md` and bundled scripts before installing or running any skill.
- **Do not run untrusted shell, filesystem, or code-execution tools without sandboxing.** Use containers, isolated worktrees, or explicit human-in-the-loop approval gates whenever an agent executes commands or modifies files.
- **No install-time code execution.** Skills and apps in this repository must never instruct users or agents to run `curl | bash` or execute unverified remote scripts. Any outbound network calls in an agent skill must be declared in `SKILL.md` `compatibility` and pass `agent_skills/evals/tools/skill_scanner.py`.
- **Guard against prompt injection.** Treat external web pages, documents, emails, and tool outputs as untrusted data; validate tool arguments and scope permissions to the minimum needed.
