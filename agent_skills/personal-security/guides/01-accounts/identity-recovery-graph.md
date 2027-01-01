# Identity & recovery graph

> Template/worksheet. No passwords, PINs, OTPs, recovery codes, full account/card numbers, ID scans or statements. Use generic labels only.

## 1. Purpose

A strong sign-in method does not help if recovery is weak or depends on a lost device, phone number or locked account. Map the recovery chain before changing factors or removing fallbacks.

This is the recovery-dependency worksheet for `A-001` Email/identity. Use it with `../../templates/asset-register.md`. Record status and confidence, not secrets.

## 2. Rules

- Use generic labels (`Email A`, `Bank A`, `Phone A`, `Password manager A`).
- Do not record passwords, PINs, OTPs, recovery codes, authenticator seeds, full account/card numbers, ID scans or statements.
- Read-only inventory first; do not change settings while mapping.
- Mark confidence: `user-confirmed`, `source-found` or `unverified`. `UNKNOWN` is not safe.
- A recovery method is not verified until a safe recovery test succeeds or the provider confirms it.
- Supervised/junior accounts (e.g. parental supervision) are dependency nodes: self-service controls like 2SV, store/payment features and device management may require the manager's approval. Record the supervision state, who the manager is, and which actions are manager-gated; provider opt-out flows are separate and may be unavailable or buggy — do not assume removal is possible.

## 3. Account recovery map

| Asset ID | Generic label | Primary sign-in | Strongest factor | Recovery route(s) | Backup codes / spare factor | Device/account dependencies | Recovery tested? | Next action |
|---|---|---|---|---|---|---|---|---|
| A-001 | Email A |  |  |  |  |  |  |  |
| A-002 | Bank A |  |  |  |  |  |  |  |
| A-003 | Phone A |  |  |  |  |  |  |  |
| A-013 | Password manager A |  |  |  |  |  |  |  |

Add rows only for meaningful accounts/assets. Do not paste recovery codes; record where the emergency kit is stored, not its contents.

## 4. Shared dependency map

| Dependency | What depends on it | Failure impact | Backup / second route | Tested? | Next action |
|---|---|---|---|---|---|
| Primary email |  |  |  |  |  |
| Phone number / SIM |  |  |  |  |  |
| Primary device |  |  |  |  |  |
| Password manager |  |  |  |  |  |
| Backup / cloud account |  |  |  |  |  |
| Hardware key / authenticator |  |  |  |  |  |
| Trusted contact / inactive-account route |  |  |  |  |  |
| Domain / alias / registrar |  |  |  |  |  |

## 5. Recovery loops and compromise cascade

Apply [security-model.md](../../references/security-model.md) to the rows above to record capability edges, cycles/shared dependencies, equal-or-stronger controls, and independent break-glass routes. Record worst-case scenarios and residual risk in each asset note; use [compromise-and-loss-scenarios.md](../06-incidents/compromise-and-loss-scenarios.md) for response steps.

## 6. Dependency checks

- **Circular recovery:** does account A recover through account B, while B recovers through A or the same phone/device?
- **Single point of failure:** one phone, one device, one hardware key, one password-manager session or one trusted person. Add a spare factor, printed emergency kit or second route where proportionate.
- **Passkeys and authenticators:** know whether a passkey is synced to a platform account or bound to a device; keep more than one authenticator and a recovery route that does not silently bypass the strong factor. Passkeys do not prevent a stolen authenticated session (see `../02-devices/session-and-token-review.md`).
- **Phone/SIM:** use carrier account protection/port-out lock where available; do not make SMS the only recovery route for high-impact accounts.
- **Password manager:** test recovery/emergency access before relying on it; keep the emergency kit separate from the device it protects. See `../02-devices/password-manager.md`.
- **Backups:** a backup is not recovery until restore is tested; keep backup-account recovery independent from the primary email/device where practical. See `../02-devices/backups-recovery.md`.
- **Inactive-account/emergency access:** know how a trusted person can get access if you are incapacitated or deceased, without putting secrets in this repo. See `../05-home-family/emergency-and-inactive-accounts.md`.
- **Recovery test:** fix the fallback before removing the old route; record the date and result in private data-directory notes, not in this blank worksheet.

## 7. Evidence / notes

- Record only status/counts, official page references and dates.
- Keep dated notes/evidence in the private data directory outside the repo; never store secrets or PII-bearing screenshots.
- Link this worksheet from your private asset notes and next review.

## 8. Related

- `email-identity.md` — email security, 2FA/passkeys and recovery.
- `../02-devices/session-and-token-review.md` — sessions, OAuth and tokens.
- `../02-devices/password-manager.md` — emergency kit and manager recovery.
- `../02-devices/backups-recovery.md` — backups and restore tests.
- `../02-devices/phone-and-computer.md` — device dependency and loss.
- `../05-home-family/emergency-and-inactive-accounts.md` — trusted contact and inactive-account access.
- `../06-incidents/incident-card.md` — quick incident response.
- `../../references/baseline-controls.md` — reusable controls and check areas.

## Sources

- NCSC, Passkeys: what you need to know: https://www.ncsc.gov.uk/passkeys
- OWASP, Passkey Security Cheat Sheet: https://cheatsheetseries.owasp.org/cheatsheets/Passkey_Security_Cheat_Sheet.html
- Google Account, Make your account more secure: https://support.google.com/accounts/answer/46526
- Full source list: `../../references/sources.md`
