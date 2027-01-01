# Evidence packet

> Redacted fallback when no browser session or connector is available. No passwords, PINs, OTPs, recovery codes, tokens, cookies, app passwords, full account/card numbers, ID scans, full message bodies, or PII.

Labels: sensitivity=<value>; lifecycle=<value>; review_after=<YYYY-MM-DD>
Label rules: [file-classification.md](../references/file-classification.md)

## Item

- Item ID:
- Generic label:
- Collection date:
- Collection source: official settings / email signal / user confirmation / official docs
- Notes:

## Requested checks

The agent fills the checklist from the item's guide and [baseline-controls.md](../references/baseline-controls.md). For `A-001` Email/identity, use the rows below.

| Check | Result | Source / evidence | Confidence |
|---|---|---|---|
| 2FA / passkey methods |  |  |  |
| Recovery email |  |  |  |
| Recovery phone |  |  |  |
| Forwarding / filters / delegated access |  |  |  |
| Connected apps / OAuth scopes |  |  |  |
| App passwords / API / older sign-in access |  |  |  |
| Active sessions / trusted devices |  |  |  |
| Backup-code storage location |  |  |  |
| Recent security alerts / breach notices |  |  |  |
| Recovery dependencies / circular recovery |  |  |  |

## Rules

- Use generic labels, counts, booleans, dates, and provider names only.
- Record where recovery material is stored, never its contents.
- Unknown is a finding, not a pass. Do not guess.
- Keep filled-in packets in the private data directory outside the repo.
