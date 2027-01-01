# Asset note

> Static entry for one asset class or meaningful account. No passwords, PINs, OTPs, recovery codes, tokens, OAuth codes, API keys, session cookies, full account/card numbers, personal data dumps, ID scans, statements, health/medical documents, file contents, full device identifiers, camera/live-access details, or other secrets. Use generic labels only.

Labels: sensitivity=<value>; lifecycle=<value>; review_after=<YYYY-MM-DD>
Label rules: [file-classification.md](../references/file-classification.md)

## Current state

- Audit status: `research_needed`
- Audit status reason (for stale/not_applicable):
- Asset ID:
- Generic label:
- Scope:
- Jurisdiction / data holder:
- Decision / rationale / accepted risk: Not decided yet — record chosen tier, why, accepted risk, owner, and re-review trigger.
- Last reviewed:
- Next review:
- Next action:

For A-009, treat this note as a work queue for unknown/unaccounted assets, not an assertion that everything is missing.

## Worst-case scenarios

Use generic labels and record status/confidence, not secrets.

| Scenario | Blast radius / cascade | What still protects access | Detect / first 10 minutes | Recovery / verification |
|---|---|---|---|---|
| Compromise |  |  |  |  |
| Loss / lockout |  |  |  |  |
| Recovery loop / shared dependency |  |  |  |  |

- Independent break-glass path (not the same accounts, phone, or device):
- Recovery loop/cascade check (who can reset whom):
- Last scenario review / test:

## Privacy/security baseline

| Control | Status | Evidence/date | Next action |
|---|---|---|---|
| Data minimization |  |  |  |
| Data use/training/ads/third-party sharing |  |  |  |
| Sharing/OAuth/public links |  |  |  |
| Retention/export/delete/inactive |  |  |  |
| Agent/automation/standing actions |  |  |  |
| Access/recovery/sessions |  |  |  |
| Incident/revoke/report |  |  |  |

## Related

- Domain guide:
- Asset register: `asset-register.md`
- Keep evidence and filled-in notes in the private data directory outside the repo.
