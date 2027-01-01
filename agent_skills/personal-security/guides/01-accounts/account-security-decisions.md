# Account security decisions — what controls does this account get?

> No real identifiers or account data in this file. Filled-in decisions live in the private data directory asset notes.

Use this guide when an audit reaches an asset's `security`/`recovery`/`data_sharing` check areas, or when a user asks "how should I secure this account?" The answer is a **proposed control set the user approves** — not a checklist the agent silently applies, and not only a 2FA question.

## Scope rule — which accounts get their own decision

- **Independent credentials or recovery = own asset row.** A separate email account, a GitHub org with its own membership/2FA policy, a workspace with separate login — each gets its own decision record.
- **OAuth grants and linked apps inside a parent account are not sub-accounts.** They inherit the parent's controls and are reviewed under `data_sharing` (see [data-use-and-training.md](data-use-and-training.md) and the session/token guide), not given separate security decisions.
- **Supervised/junior accounts** (Family Link, parental controls) may have factor enrollment controlled by a manager — document who controls it instead of fighting supervision.

## The control menu

For each asset, the agent proposes from this menu based on value-at-risk (money / identity / recovery-root / messages / data / low). Baseline tiers in [baseline-controls.md](../../references/baseline-controls.md#how-to-use-the-control-cards) set the default minimum; the user may approve more, less (with recorded accepted risk), or defer.

| Control | What it stops | Typical friction |
|---|---|---|
| Strong unique password (password manager) | Credential stuffing, reuse | Low |
| 2FA — passkey/security key | Phishing, password-only breach | Medium |
| 2FA — authenticator app (TOTP) | Password-only breach | Low–medium |
| 2FA — push approval on trusted device | Password-only breach | Low; approving device must be secured |
| 2FA — SMS/WhatsApp/email codes | Password-only breach (weakest; phishable, SIM-swapable) | Low; never sole factor on high-value accounts |
| Session/token review + revocation | Stolen sessions bypass 2FA | Periodic |
| Recovery path verified + spare factor stored | Lockout after factor/device loss | One-time setup |
| Data-use off (training/ads/analytics/third-party) | Provider misuse of account data | Per-provider; see [data-use-and-training.md](data-use-and-training.md) |
| Minimal OAuth scopes / app passwords | Third-party overreach | Per-app |
| Login/new-device alerts | Undetected access | Low |

Method ranking for 2FA: passkey/security key > TOTP > push > SMS/WhatsApp > email codes. Two independent weaker factors beat one strong factor only when they fail independently. "Remember this device" weakens 2FA on stolen unlocked devices — note it, don't panic.

## Lockout math — before enabling any factor

Enabling a factor without a recovery path converts breach risk into guaranteed lockout. Before turning anything on:

1. Verify the account's recovery email/phone actually works (tested, not assumed).
2. Save backup/recovery codes to the password manager or offline kit — never in chat, notes, or cloud docs.
3. For recovery-root assets, check the [identity recovery graph](identity-recovery-graph.md) — do not create or remove recovery edges blindly; see [security-model.md](../../references/security-model.md) and [compromise-and-loss-scenarios.md](../06-incidents/compromise-and-loss-scenarios.md).
4. Record: method chosen, spare factor location, recovery test date.

## Decision rule

1. **Agent proposes** a control set per asset: baseline tier minimum + extras justified by value-at-risk and observed gaps.
2. **User decides per control**: approve / modify / defer. Declined controls become recorded accepted risks with a review date — an accepted risk does not turn a `FAIL` into `PASS` (see [finding-rules.md](../../references/finding-rules.md)).
3. **High-risk changes** (recovery email/phone, removing a factor, sign-out-all, password change) always get explicit per-item confirmation, never bundled "approve all".

## Decision record (asset note)

| Field | Value |
|---|---|
| Account | asset ID + generic label |
| Value at risk | money / identity / recovery-root / messages / data / low |
| Controls proposed | from the menu above |
| User decision | per control: approve / modify / defer |
| Accepted risks | declined controls + rationale + review date |
| State observed | per control: on / off / partial / unclear (with evidence ID) |

## Verdict mapping

- High-value account missing a baseline-tier control → `security` = `FAIL`.
- Control on but ineffective (SMS-only on a bank, untested backups, encryption without recovery path) → `FAIL` or documented accepted risk.
- State unobservable after exhausting collection modes → `UNKNOWN`; queue needs-user per [finding-rules.md](../../references/finding-rules.md).
- Consciously unsecured low-value account → decision recorded; does not block `PASS` on other checks.

## Related

- [Baseline controls](../../references/baseline-controls.md) — per-asset-type minimum tiers; use as proposal defaults.
- [Data use & training](data-use-and-training.md) — the data-use control's per-account worksheet.
- [Identity recovery graph](identity-recovery-graph.md) — recovery dependencies before changing factors.
- [Session & token review](../02-devices/session-and-token-review.md) — sessions bypass 2FA; reviewed separately.
