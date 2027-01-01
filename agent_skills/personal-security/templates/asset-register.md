# Asset register — master index

> A planning list of meaningful accounts, devices, and recovery paths. No secrets or full identifiers — use generic labels only.

Labels: sensitivity=<value>; lifecycle=<value>; review_after=<YYYY-MM-DD>
Label rules: [file-classification.md](../references/file-classification.md)

## Rules

- One row per class/meaningful account/device class. Per-device inventory lives in `../guides/03-network/connected-devices.md`; keep dated snapshots in the private data directory. Do not create `A-003-phone-1` for every device; use `device_ref` only for per-device checks.
- Use an ID (`A-001`) and a generic label (`Email A`, `Bank A`, `Phone A`).
- Record separate email accounts as their own asset rows (`Email A`, `Email B`), and record recovery loops, cascades, and worst-case scenarios in the identity recovery graph and asset note rather than new asset rows; see [security-model.md](../references/security-model.md).
- Keep the master table directly under `## Master rows`; validation reads statuses only from that table and maps columns from its header.
- Do **not** store account/card numbers, passwords, PINs, OTPs, recovery codes,
  ID scans, or statements. Keep those in the password manager or official app.
- Include shared/joint access and recovery paths, not just the primary user.
- `UNKNOWN` is not safe; apply [finding-rules.md](../references/finding-rules.md) for verdicts and `NOT_APPLICABLE` reasons.
- Link to the domain doc for details; do not duplicate full tables in every file.
- Every asset records a data-use/training/ads/third-party sharing check in its asset note, with an observed setting or a `NOT_APPLICABLE` reason; use [data-use-and-training.md](../guides/01-accounts/data-use-and-training.md).
- Static entry/working note: copy the `asset-note.md` template into `assets/` as `A-###.md`; keep filled-in notes and evidence there.
- The “unknown/unaccounted” row is deliberate: it is a work queue, not an
  assertion that everything is missing.

## Device inventory

`A-003`, `A-004` and `A-007` are class-level records. The current device list
is `../guides/03-network/connected-devices.md`; keep dated device snapshots and
proof in the private data directory. Unknown/unmatched devices reconcile into the A-009 work queue. Do
not create per-device asset rows by default; use `device_ref` only when a check
is device-specific.

## Status and labels

Asset audit status values are defined once in [account-classification-and-prioritization.md](../references/account-classification-and-prioritization.md); file label rules are defined once in [file-classification.md](../references/file-classification.md). Use only values from those files.

## Master rows

| ID | Generic label / class | What it protects | Impact | Access / recovery | Status | Next action | Link |
|---|---|---|---|---|---|---|---|
| A-001 | Email/identity — primary email + recovery | Account recovery, communications, password resets | High | Self / recovery contacts | `research_needed` | List providers, recovery methods, 2FA, sessions; use the identity recovery graph | `../guides/01-accounts/email-identity.md`, `../guides/01-accounts/identity-recovery-graph.md` |
| A-002 | Finance — banks, UPI, cards, loans/EMI | Money, payments, credit/loan access | High | Self / joint / authorized users | `research_needed` | Generic inventory, shared access, alerts, mandates | `../guides/01-accounts/finance-banks.md` |
| A-003 | Phone/device — phone, tablet, watch | 2FA/recovery, payments, photos, privacy | High | Self / family | `research_needed` | Lock, encryption, updates, backup/restore | `../guides/02-devices/phone-and-computer.md`, `../guides/02-devices/backups-recovery.md` |
| A-004 | Computer / backup — laptop, drive, cloud backup | Documents, photos, account recovery data | High/Medium | Self / shared | `research_needed` | Encryption, backup success, restore test | `../guides/02-devices/backups-recovery.md` |
| A-005 | Router / home network | Home devices, privacy, remote access | Medium | Self / household | `research_needed` | Admin password, Wi-Fi, remote admin, firmware | `../guides/03-network/router-and-wifi.md` |
| A-006 | Health data — portals, apps, records | Sensitive health/financial data | Medium/High | Self / caregiver / insurer | `research_needed` | Portal 2FA, sharing/permissions, export/delete rights | `../guides/04-health-data/health-apps-portals.md` |
| A-007 | Smart home / IoT — cameras, locks, speakers, hubs | Home access, privacy, safety | Medium | Self / family / guests | `research_needed` | Inventory, default credentials, firmware, network isolation | `../guides/05-home-family/smart-home-shared-access.md` |
| A-008 | Shopping / subscriptions | Payments, privacy, recurring charges | Low/Medium | Self / shared | `research_needed` | Payment methods, 2FA/alerts, subscriptions | `../guides/01-accounts/shopping-subscriptions.md` |
| A-009 | Unknown / unaccounted | Unknown | Unknown | Unknown | `research_needed` | Reconcile from official statements/apps/lists | — |
| A-010 | AI assistants/agents — chat, copilots, MCP/tool connectors | Communications, calendar, files, payments/actions | High | Self / family / tool providers | `research_needed` | List assistants/agents, access scopes, tools/connectors and standing actions; remove unused | `../guides/01-accounts/ai-assistants.md` |
| A-011 | Government ID (India) — Aadhaar/DigiLocker/PAN | Identity, KYC/tax/benefits | High | Self / official verifier | `research_needed` | Secure ID accounts, review linked access/sharing, note ID-theft response | `../guides/01-accounts/government-id.md` |
| A-012 | Digital property — domains/aliases/websites | Recovery root, identity, services | High/Medium | Self / registrant/registry | `research_needed` | Inventory domains/aliases/websites, renewals, 2FA and recovery access | `../guides/01-accounts/digital-property.md` |
| A-013 | Password manager / emergency kit | All credentials/recovery | High | Self / trusted contact | `research_needed` | Review manager/2FA/device access and emergency-kit recovery | `../guides/02-devices/password-manager.md` |
| A-014 | Social accounts — profiles, sign-in providers, linked apps | Identity recovery, communications, OAuth access | High | Self / family / connected apps | `research_needed` | List social accounts/sign-in providers, linked apps, recovery methods, 2FA and sessions | `../guides/01-accounts/social-messaging-cloud.md` |
| A-015 | Messaging — phone/email, linked devices, backup | Communications, recovery, sensitive messages | High/Medium | Self / family / linked devices | `research_needed` | List messaging accounts, linked devices, backup/recovery settings and unknown sessions | `../guides/01-accounts/social-messaging-cloud.md` |
| A-016 | Cloud storage — Drive/OneDrive/iCloud/other | Documents, photos, backups, shared data | High/Medium | Self / shared / external collaborators | `research_needed` | List cloud accounts, shared/public links, external collaborators, connected apps and retention/delete options | `../guides/01-accounts/social-messaging-cloud.md` |

## Decision / risk record

For each row that is `decided` or `validated`, record: decision, rationale,
accepted risk, owner, and re-review trigger. If no decision is recorded, the row
stays `research_needed`; `decided` without a rationale is incomplete.

## Deep baseline worksheets

Use these alongside the asset rows; keep secrets out of all of them.

- [Identity & recovery graph](../guides/01-accounts/identity-recovery-graph.md) — recovery dependencies, circular recovery and single points of failure.
- [Sessions, tokens & OAuth review](../guides/02-devices/session-and-token-review.md) — active sessions, connected apps, app passwords and tokens.
- [Backups & account recovery](../guides/02-devices/backups-recovery.md) — backups, restore tests, recovery materials.
- [Software & device supply chain](../guides/02-devices/software-supply-chain.md) — apps, extensions, firmware, packages and hooks.
- [Legal, terms & recourse](../references/legal-and-recourse.md) — terms, ownership/inactive-account settings, data rights and dispute routes.
- [Data use & training](../guides/01-accounts/data-use-and-training.md) — per-account provider data-use, training, ads, and third-party sharing worksheet.
- [Fraud & account takeover](../guides/06-incidents/fraud-account-takeover.md) — golden-hour steps, payment safety and scam recovery.
- [Baseline controls](../references/baseline-controls.md) — minimum/strong controls and check areas.

## How to add a row

1. Use a generic label and the next free ID; do not copy account numbers, secrets, or full identifiers.
2. State what it protects and the realistic impact; flag recovery-root or critical-dependency assets.
3. Record who can access it, including joint/shared/authorized users.
4. Record the recovery path and whether it is tested; map loops/cascades in the identity recovery graph and asset note.
5. Set an audit status and one next action; link the domain doc.
6. Record the data-use/training/ads/third-party sharing decision or reason it is not applicable.
7. Complete the worst-case scenarios for high-impact/recovery-root assets.
8. Re-check on change/incident or by the next-review date.
