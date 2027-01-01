# Account classification and prioritization

Use this reference to choose what to audit first and how to group work. The user's priority wins; incidents override everything.

This reference covers asset impact, audit order, and audit status only. File sensitivity, lifecycle labels, retention, and disposition are defined in [file-classification.md](file-classification.md).

## Classification

Classify by what the asset protects and can recover, not by app popularity.

| Class | Examples | Default impact |
|---|---|---|
| Identity/recovery root | Primary email, phone number, password manager, recovery contacts | High |
| Money/payments | Banks, UPI, cards, loans/EMI, payment wallets | High |
| Agent/automation access | AI assistants, connectors, MCP servers, API tokens, standing actions | High |
| Crypto/keys | Wallet seeds/keys, signing devices | High |
| Identity documents | Aadhaar/DigiLocker/PAN, government portals | High |
| Digital property | Domains, aliases, websites, DNS, registrar/hosting | High/Medium |
| Communications/social | Social profiles, messaging, sign-in providers, linked devices | High/Medium |
| Cloud/documents | Cloud storage, photos, backups, shared links | High/Medium |
| Devices | Phone, computer, tablet, external drives, routers | High/Medium |
| Health/home | Health portals, smart home, cameras, locks, shared household access | Medium/High |
| Shopping/subscriptions | Stores, subscriptions, saved payment methods | Low/Medium |
| Work/school/children | Managed or shared accounts | Usually notes in a relevant class, not a separate class by default |

If an asset can reset, recover, or observe several higher-impact assets, classify it at the highest class it can affect. Record shared/joint access and recovery dependencies in the same row or note.

### Critical dependencies and recovery loops

An asset whose compromise or loss can reset, unlock, or observe several higher-impact assets is a critical dependency/recovery root; audit it first and require equal-or-stronger controls. Apply [security-model.md](security-model.md) for separate-email asset rows, recovery cycles, and break-glass routes; record loops and cascade scenarios in the identity recovery graph and asset note, and use [compromise-and-loss-scenarios.md](../guides/06-incidents/compromise-and-loss-scenarios.md) for playbooks.

## Priority order

Default order when no incident or user priority is active:

1. **Email/identity** (`A-001`) — recovery hub for other accounts.
2. **Password manager/emergency kit** (`A-013`) — access to many credentials.
3. **Finance/banks** (`A-002`) — money, payment, and dispute risk.
4. **Phone/computer** (`A-003`) and **backups** (`A-004`) — lock, encryption, update, restore.
5. **Router/network** (`A-005`), **smart home/IoT** (`A-007`), and **AI assistants/agents** (`A-010`) — network, device, and agent access.
6. **Government ID** (`A-011`), **digital property** (`A-012`), and **identity recovery graph** (`A-001` recovery worksheet) — identity, domains, aliases, circular recovery.
7. **Social** (`A-014`), **messaging** (`A-015`), and **cloud storage** (`A-016`) — sharing, sessions, linked access.
8. **Health** (`A-006`) — official portal/app permissions and data rights.
9. **Home/family/inactive accounts** and **shopping/subscriptions** (`A-008`) — shared access, inactive accounts, recurring charges.
10. **Unknown/unaccounted** (`A-009`) — reconcile after the first pass.
11. **Incidents** — use the incident card and fraud guide immediately when something is wrong; do not wait for routine order.

## Audit status

Asset audit status values are defined once in the JSON block below. `check-results.py` validates statuses against the private ledger and reports inconsistencies without rewriting the status. `validated` requires at least one `PASS` ledger row; a validated asset whose latest `PASS` `next_review` has passed is reported as `stale`.

```json
{
  "schema_version": 1,
  "audit_status": {
    "identified": "Asset exists and is listed.",
    "research_needed": "Controls, capabilities, or standards have not been checked yet.",
    "decided": "Chosen tier and rationale are recorded.",
    "validated": "Deterministic check recorded with date and evidence.",
    "stale": "Needs re-check.",
    "not_applicable": "Reason is required."
  },
  "status_rules": {
    "decided": {
      "requires_rationale": true
    },
    "validated": {
      "requires_pass_result": true,
      "stale_when_next_review_passed": true
    },
    "not_applicable": {
      "requires_reason": true
    }
  }
}
```

## Triage rules

- Start a first pass with high-impact identity, money, recovery, and agent-access assets; pilot 5–10 read-only checks before expanding.
- Prefer breadth first: map the inventory, then verify controls on the highest-impact assets.
- Apply [finding-rules.md](finding-rules.md) for `UNKNOWN` and verdict discipline; a stronger security claim needs a source or user confirmation.
- A weak signal (for example, an old receipt or a password-changed email) is an inventory hint, not proof of current state.
- Keep audit and remediation separate. Fixes happen only after the user approves exact action IDs.
- If an asset is unaccounted for, keep it in `A-009` until reconciled; do not silently drop it.
- If a recovery change could lock the user out, verify an independent recovery path first and flag it as high risk.

## Recheck triggers

Recheck an item when the provider/UI changes, after an incident or near miss, after changing a recovery path or factor, or by its `next_review` date. A yearly review is a minimum, not a guarantee.
