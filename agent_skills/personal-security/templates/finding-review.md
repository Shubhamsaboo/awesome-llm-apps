# Finding review

> One item per review. No passwords, PINs, OTPs, recovery codes, tokens, cookies, full account/card numbers, ID scans, full message bodies, or PII. Use generic labels and asset IDs in replies, approval blocks, logs, and reports; never repeat full identifiers provided by the user or a page. Route sensitive details to a private report/review file and share only its path and section in chat. Keep any label-to-identifier map in private `~/.personal-security/notes/session-notes.md` only. Keep filled-in reviews in the private data directory (`~/.personal-security/reviews/` by default), never in the repository.

Labels: sensitivity=<value>; lifecycle=<value>; review_after=<YYYY-MM-DD>
Label rules: [file-classification.md](../references/file-classification.md)

## Item

- Asset ID: `A-###`
- Generic label:
- Evidence received:
- Overall status: `COMPLETE` / `PARTIAL` / `INSUFFICIENT_DATA` / `CAPABILITY_GAP` / `BLOCKED_NEEDS_APPROVAL`
- Collection mode: read-only connector/API/MCP / user-signed-in browser automation / redacted packet or manual / computer-use remediation
- Access and automation preflight ([policy](../references/access-and-automation.md)): provider source + date; outcome allowed/limited/blocked/unclear; account-lock risk; chosen path and fallback
- Scope mode: single item / full register, read-only
- Last reviewed:
- Next review:

## Evidence

| ID | Field | Observation | Source | Date | Confidence |
|---|---|---|---|---|---|
| E-01 |  |  |  |  |  |

## Coverage

| Check | Observation | Attempted modes / blocker | Verdict | Evidence | Action |
|---|---|---|---|---|---|
|  |  |  | PASS / FAIL / UNKNOWN / NOT_APPLICABLE | E-01 |  |

Apply [finding-rules.md](../references/finding-rules.md) for `UNKNOWN`/`NOT_APPLICABLE` and record what was attempted before `UNKNOWN`; add human-only blockers to the [needs-user list](needs-user.md). Every asset covers provider data use/training/ads/third-party sharing as a `privacy` check or records `NOT_APPLICABLE` with a reason.

## Findings

### Good

| Finding | Confidence | Evidence |
|---|---|---|
|  |  |  |

### Bad

| Finding | Risk | Confidence | Evidence |
|---|---|---|---|
|  |  |  |  |

### Unknown

| Finding | Why unknown | Attempts / blocker | How to verify |
|---|---|---|---|
|  |  |  |  |

## All action items

| Action ID | Action | Priority | Risk / lockout / dependency | Verification | Recommended? |
|---|---|---|---|---|---|
| ACT-001 |  |  |  |  |  |

## Approval block — end of scope

Present one block per scope, not per item. In full-register mode, include every `FAIL` action ID collected across the register and present it only after collection is complete. In single-item mode, include this item's actions.

Reply with one option:

- [ ] Approve recommended actions: ACT-...
- [ ] Approve selected: ACT-...
- [ ] Defer
- [ ] Not now

Approval covers only the listed action IDs. High-risk actions require explicit confirmation in the reply: recovery email/phone change, removing a factor, signing out all devices, password change, account deletion, or payment.

- Execution mode after approval: browser-assisted / manual
- Next item proposal (single-item mode only): `A-00X` — note why; not executed yet

## Needs user

| ID | Asset / check | Exact human-only action | Why blocked | Status |
|---|---|---|---|---|
| U-01 |  |  |  | Open |

Use one consolidated needs-user list for the whole audit; do not ask the user for secrets.

## Verification after approval

| Action ID | Result | Evidence | Notes |
|---|---|---|---|
|  |  |  |  |
