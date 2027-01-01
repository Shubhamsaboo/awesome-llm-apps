# Access and automation policy

> Single source of truth for choosing how an audit collects evidence and performs approved remediation. Other docs link here; do not duplicate this decision order.

## Provider automation preflight

Before choosing an access path for an asset, the agent researches the provider's current official documentation, terms, help pages, and known automation behavior. Do not ask the user to do this research.

Record for the asset:

- Asset ID and generic label.
- Provider and official source links, with the date checked.
- Is an official read-only API, OAuth connector, MCP server, connector, or export available for the needed fields?
- Does the provider permit user-signed-in browser automation or browser assistance, or does it prohibit or block it?
- Any CAPTCHA/login wall, rate limit, sensitive-activity challenge, or tenant/admin restriction?
- Account-lock or suspicious-activity risk if automation is used.
- Outcome: `allowed`, `limited`, `blocked`, or `unclear`; chosen access path and fallback reason.

Outcome handling:

- `allowed` with low account-lock risk — use the least-effort safe automated path that works.
- `limited` — use only the permitted capability; do not bypass limits or blocks.
- `blocked`, `unclear`, or material account-lock risk — do not automate; use guided manual or redacted fallback.
- Never treat an unclear policy as permission. Prefer the conservative path and record the limitation.

## Access order

1. **Official read-only connector/API/MCP** — preferred when it exposes the exact fields needed, uses read-only scopes, and the provider permits it.
2. **User-signed-in local browser automation** — next when the provider permits it, the session is isolated, and account-lock risk is low; read only approved official pages.
3. **Local device shell (terminal/ADB/console)** — for device-resident state that no web page exposes (installed apps, permission usage, device-admin services, encryption state). Read-only commands only; follow the check-vs-never-touch boundaries in [apps-permissions.md](../guides/02-devices/apps-permissions.md#audit-boundaries--what-to-check-vs-never-touch). Requires explicit user enablement (e.g. USB debugging) and revocation after the audit.
4. **Guided manual checks or redacted evidence packet** — when no safe tool exists, the provider blocks automation, or automation risks the account. Give exact steps and keep it minimal.
5. **Computer-use remediation** — only after exact action IDs are approved for remediation; never the default read-only audit mode.

MCP/API is preferred, not mandatory. Many providers do not offer one; requiring it would block the audit. Conversely, do not use browser automation just because it is available if the provider blocks or restricts it.

## User-burden rule

- The agent does the preflight research, tool selection, navigation, evidence recording, and fallback choice.
- The user handles only human-only steps: login, passkey, OTP, CAPTCHA, consent, payment, and final approval.
- Batch human steps in the consolidated needs-user list, continue other safe assets in full-register mode, and do not ask the same setup question per item.
- Manual fallback is an exception, not the default. Keep it exact and short; never ask a non-technical user to research provider policies or choose tooling.
- If provider restrictions make a check hard, explain the chosen safe fallback and what the user must do, not the whole provider policy.

## Hard boundaries

- Never bypass CAPTCHA, 2FA, login walls, device checks, rate limits, provider blocks, or account-lock warnings.
- Do not request, extract, or reuse cookies, passwords, OTPs, recovery codes, or session tokens as an automation workaround.
- Do not scrape or automate where provider terms prohibit it; do not switch to an unapproved method when one path is blocked.
- A signed-in browser or computer-use session is privileged; "read-only" is a workflow rule, not a technical sandbox.
- Stop the affected check on a block, account-lock risk, unexpected UI, or new permission prompt; record the result and fall back.

## Recording and verdicts

- Record the chosen access path and preflight outcome in the finding review.
- For ledger rows, record `attempted_modes`, `blocked_by` (use `automation_restricted` or `account_lock_risk` where applicable), and the reason/notes.
- Follow [finding-rules.md](finding-rules.md#exhaust-before-declaring-unknown) for `UNKNOWN` exhaustion, `CAPABILITY_GAP`, and `NOT_APPLICABLE`. A blocked or risky automation path is never `PASS`; manual fallback may be a valid coverage path, not a failure.

## Related

- [Evidence collection](evidence-collection.md) — collection mechanics, browser guardrails, connector scope rules, and evidence format.
- [Host notes](host-notes.md) — host capability detection, known limits, and capture fallbacks.
- [Legal, terms & recourse](legal-and-recourse.md) — provider terms, data rights, and dispute routes.
- [Baseline controls](baseline-controls.md) — privacy/security controls and check areas.
- [Check result schema](check-results.schema.json) — ledger fields and blocked-by values.
