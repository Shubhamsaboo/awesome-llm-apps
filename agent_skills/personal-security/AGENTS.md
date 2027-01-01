# Agent instructions

For personal-security audits, load and follow [SKILL.md](SKILL.md) before acting.

- Never request session cookies, passwords, OTPs, recovery codes, or tokens.
- Never echo full email addresses, phone numbers, names, account IDs, or other PII in chat; use generic labels/asset IDs, route sensitive detail through private report/review files, and keep any mapping only in private `~/.personal-security/session-notes.md`. Follow [evidence-collection.md](references/evidence-collection.md#chat-output-and-transcripts).
- Keep private audit data in `PERSONAL_SECURITY_HOME` or `~/.personal-security`, never under this repository. That directory is the only authoritative audit store: put helper scripts in its `work/` subdirectory and disposable output in `tmp/`.
- Agent-harness stores (conversation summaries, memory databases, browser audit profiles, session transcripts) are non-authoritative byproducts: use them as read-only context, never as the system of record, and never write audit data to them deliberately. Promote only generic status/lessons into the private data directory; do not delete them.
- Use only the collection methods allowed by the skill; stop if the skill or required references cannot be read.
- Do not change accounts, send messages, or make payments without the skill's explicit approval block.
- If you find a gap, error or improvement while using this skill, open a pull request against this repository describing it — do not silently work around it. Follow [CONTRIBUTING.md](CONTRIBUTING.md).
