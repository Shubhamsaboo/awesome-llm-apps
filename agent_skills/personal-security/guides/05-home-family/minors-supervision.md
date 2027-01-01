# Minors, supervision & family accounts

> No passwords, OTPs, account IDs or children's personal data in this file. Use generic labels ("Child A") and keep mapping in the private data directory.

Supervision (Google Family Link, Apple Family Sharing, carrier family plans, school-managed accounts) changes what an account can do — and what *you* can audit. A supervised account may block self-service security changes (2SV enrollment, app installs, payment methods) that the child would otherwise control.

## 1. Inventory

| Person | Account type | Supervision provider | What supervision controls | Who is supervisor | Graduation/exit plan |
|---|---|---|---|---|---|
|  |  |  |  |  |  |

- Record which accounts are supervised vs adult-owned, and who holds the supervisor role.
- Note school/employer-managed accounts separately — those have their own admin and rules.

## 2. What supervision blocks (check, don't assume)

Supervision can silently disable security features the audit expects:

- **2SV/2FA enrollment** — some supervised accounts cannot enable it; verify rather than mark FAIL-able-by-user.
- **App store / install control** — supervised accounts may not manage their own installs (e.g. Play Store restrictions).
- **Password/credential changes** — supervisor may approve or perform them.
- **Recovery options** — recovery email/phone may be fixed by the supervisor.
- **Data-use settings** — training/ads toggles may be locked.

When a supervised account blocks a required control, record it as `BLOCKED_BY_SUPERVISION` with the supervisor as the action owner — not as a user failure.

## 3. Protection

- The supervisor's own account is now a single point of failure for the child's digital life — apply the strongest controls (2FA, recovery graph) to the *supervisor* account first.
- Keep the child's recovery paths independent where the provider allows (recovery email the child controls, not only the parent's).
- Review supervised permissions periodically: what the child can install, buy, contact, and which apps hold notification/location access.
- Plan the exit: know the provider's graduation/age-out process *before* it's needed (requirements vary; some require the child to reach an age threshold or the supervisor to initiate). If graduation fails or is unavailable, escalate through official support — do not work around it with shared credentials.

## 4. If supervision is the blocker

1. Identify which specific control is blocked and confirm it is supervision (not a settings location you haven't found).
2. Route the action to the supervisor/parent via needs-user — they act, not the child.
3. If the provider offers no path (supervision stuck, graduation fails), document it and use official support channels; keep evidence of attempts.
4. Never share the supervisor's credentials with the child or vice versa to "work around" a block.

## 5. Related

- `../01-accounts/identity-recovery-graph.md` — supervisor as recovery dependency.
- `../02-devices/apps-permissions.md` — app permission review on supervised devices.
- `emergency-and-inactive-accounts.md` — what happens to accounts if supervisor is unavailable.
- `../../references/baseline-controls.md` — control tiers.

## Sources

- Google Family Link help: https://support.google.com/families/
- Apple Family Sharing: https://support.apple.com/family-sharing
- CISA, Individuals and Families: https://www.cisa.gov/audiences/individuals-and-families

- Full source list: `../../references/sources.md`
