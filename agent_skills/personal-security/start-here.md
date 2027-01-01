# Start here

Goal: an accurate inventory and tested recovery plan, not a security makeover. Work one section at a time; do not change account settings during a planning session.

## Optional: set up private worksheets

If you want to work through the checklists yourself, run this from the repository root:

```bash
python3 scripts/init-workspace.py
```

This copies the worksheets into `~/.personal-security` by default, or into the directory named by `PERSONAL_SECURITY_HOME`. Keep completed worksheets and evidence there, outside this repository. See [data-layout.md](references/data-layout.md) for details.

## Why email first

- Email is often the recovery hub for other accounts and services, so it is a useful first anchor.
- Memory alone is an unreliable inventory method; start from what the account and device lists show.
- One primary account keeps the first pass focused and evidence-based, with a smaller blast radius.
- A candidate inventory and test list is enough for the first pass; an exhaustive audit is a non-goal.

## Read-only audit method

For a generic request, use `scope: full register, read-only`: the agent runs every asset in priority order without per-item approval prompts, queues human-only blockers, and returns one consolidated report and one remediation approval block. Use `scope: single item` when you want to focus on one asset or incident; in both modes start with one primary personal email account rather than every asset at once.

1. Use the least-privilege access path selected under [access-and-automation.md](references/access-and-automation.md). Do not use app passwords or ask for passwords/OTPs; manual fallback is guided and minimal.
2. Audit the email account read-only first: 2FA/passkeys, app/older sign-in access, active sessions/devices, connected apps, recovery contact, forwarding/filters, aliases/delegates, provider data-use/training settings, and recent security alerts.
3. Build the inventory from breadcrumbs, not memory: email search signals, device/app lists, password-manager/browser site lists, money/commerce records, cloud device lists, router clients, digital property, health portals, and agent/OAuth access. Record service/merchant names and counts, not message contents.
4. Mark confidence: `user-confirmed`, `source-found`, or `unverified`. Unknown is a finding, not a pass.
5. Triage high-impact assets first (identity, money, recovery, agent access). Prepare a test matrix and pilot 5–10 read-only checks before expanding.
6. Keep audit and remediation separate. Make changes only after the inventory is reviewed, one section at a time.
7. Record where recovery material is stored, never the secret itself.

Read-only access still needs privacy care: use generic labels, redact personal details, keep records in the private data directory outside the repo, and avoid over-collection. Apply the single set of file labels and disposition rules in [file-classification.md](references/file-classification.md).

For high-impact or recovery-root assets, also map recovery loops and worst-case scenarios using [security-model.md](references/security-model.md), [identity-recovery-graph.md](guides/01-accounts/identity-recovery-graph.md), and [compromise-and-loss-scenarios.md](guides/06-incidents/compromise-and-loss-scenarios.md). A separate email account with its own sign-in/recovery is its own asset row (`Email A`, `Email B`). For every account, check provider data use/training/ads/third-party sharing with [data-use-and-training.md](guides/01-accounts/data-use-and-training.md).

## Using an AI assistant

For a guided session, load [SKILL.md](SKILL.md). The assistant chooses the least-effort safe path under [access-and-automation.md](references/access-and-automation.md) after provider preflight. You handle only login/passkey/OTP/CAPTCHA/consent/payment and approval; the assistant should not ask for cookies, passwords, OTPs, or recovery codes. In full-register mode it runs the full audit in order, writes per-asset reviews, and presents one consolidated report plus one remediation approval block; in single-item mode it reviews only the requested item. Read-only navigation and explicit local read-only checks are allowed after scope approval, but fixes happen only after a separate approval.

Keep audit and remediation separate: the assistant shows Good / Bad / Unknown findings and one approval block; changes happen only after you approve exact actions. Never paste secrets or full identifiers (email addresses, phone numbers, account IDs) into chat; if you do, the assistant must not repeat them and should use generic labels/asset IDs only. Sensitive details belong in private report/review files: the assistant should give you the file path and section to open, not read the PII back in chat.

## Scope, alternatives & risks

- **Non-goals:** doing every check in the first session, changing accounts without approval, storing secrets, or implementing an assistant/agent system.
- **Rejected alternatives:** relying on a memory interview (incomplete), auditing every asset at once (high effort, low signal), broad or write-capable email access (higher risk for little audit value), starting with the agent system (threat model needs an inventory first), and app passwords (broader/long-lived credentials than read-only OAuth).
- **Easier:** a focused first pass, evidence-led inventory, reusable worksheet, clearer test list, lower blast radius.
- **Harder:** email provider support varies, manual fallback takes time, and some accounts may still be missed.
- **Risks and mitigations:** overcollection/PII, false confidence from memory, and accidental secret capture. Mitigate with generic labels, redaction, no-secret rules, confidence status, and read-only access.
- **Review trigger:** revisit this method after the first email audit or if the email provider/access method changes.

## First 30 minutes: primary email

1. Open `guides/01-accounts/email-identity.md`.
2. Check only the essentials: strongest available 2FA/passkey, recovery email/phone, forwarding/filters, connected apps, active sessions, provider data-use/training settings, and backup-code storage location.
3. Map recovery dependencies in `guides/01-accounts/identity-recovery-graph.md` if email depends on a phone, device, or another account.
4. Pick one quick win to schedule: verify a second check on your main email and confirm recovery works; make the change only in a separate remediation step.
5. Record the next action and date in your private asset register (copied from `templates/asset-register.md`) and the relevant guide copy in the private data directory.

## Optional first session: finance and banks

If finance is your priority, start with `guides/01-accounts/finance-banks.md` instead.

1. Skim `templates/asset-register.md`; add rows for what you already know. Leave the unknown bucket; do not try to fill every account at once.
2. Fill only generic labels, account type, bank/app name, purpose, who can access it, and whether app lock/2FA is on.
3. List shared access separately. Prefer official bank/UPI/joint-account features over shared passwords. Never share OTPs.
4. Record official contacts in `templates/official-contacts.md` using the official app/site, not search ads or messages.
5. Choose one quick win to schedule: verify a second check on your main bank account, confirm recovery works, and plan transaction alerts for the remediation step.
6. Write the next action and date in `guides/07-routine/monthly-review.md`.

## Suggested order after email

Start with anything urgent or an incident; otherwise use this order (the user's priority wins):

1. `guides/01-accounts/email-identity.md` — email is often the recovery route for other accounts.
2. `guides/02-devices/password-manager.md` — manager access and emergency-kit recovery.
3. `guides/01-accounts/finance-banks.md` — money, shared access, alerts, mandates.
4. `guides/02-devices/phone-and-computer.md` and `guides/02-devices/backups-recovery.md` — lock, updates, encryption, backup/restore.
5. `guides/03-network/router-and-wifi.md`, `guides/03-network/connected-devices.md`, `guides/01-accounts/ai-assistants.md`, and `guides/01-accounts/data-use-and-training.md` — network, unknown devices, agent access, provider data use.
6. `guides/01-accounts/government-id.md`, `guides/01-accounts/digital-property.md`, and `guides/01-accounts/identity-recovery-graph.md` (`A-001` recovery worksheet) — ID, domains/aliases, recovery dependencies.
7. `guides/01-accounts/social-messaging-cloud.md` — social, messaging, and cloud sharing.
8. `guides/04-health-data/health-apps-portals.md` — official portal/app, permissions, backup, sharing.
9. `guides/05-home-family/smart-home-shared-access.md`, `guides/05-home-family/emergency-and-inactive-accounts.md`, and `guides/01-accounts/shopping-subscriptions.md` — home/family, inactive accounts, shopping.
10. `guides/06-incidents/incident-card.md` and `guides/06-incidents/fraud-account-takeover.md` — know the first steps before you need them; use immediately if something is wrong.
11. `templates/asset-register.md` — reconcile unknown/unaccounted assets (`A-009`).

## Do not

- Do not change bank settings, close accounts, or reset passwords in the first session unless something is already wrong.
- Do not store passwords, PINs, OTPs, recovery codes, full account/card numbers, or ID scans in these notes.
- Do not use contact details from a suspicious message or search ad.
- Do not commit a filled-in working copy.
