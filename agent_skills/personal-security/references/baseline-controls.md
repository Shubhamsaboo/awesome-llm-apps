# Baseline controls

> Generic baseline across assets. No secrets, full account/card numbers, ID scans, or statements. Provider capabilities vary; use current official docs.

This is the shared privacy and security baseline. Domain guides add detail; the control cards below are reusable examples, not provider-specific instructions.

## Default rule

Private by default. Do not enable sharing, OAuth/tool connectors, or agent/automation access unless there is a specific need and the account owner explicitly approves it. Use the least scope, named people/apps where possible, and a review/re-revoke date.

“Explicit” means the account owner intentionally enables it for a reason — not a pre-checked box, and not a support caller/message asking for access or codes.

Some sharing is functional (family calendar, shared album, caregiver access, joint bank access). Use the minimum scope and an expiry/review; document why.

Non-essential provider data use follows the same opt-in rule; see **Data use and training** below.

## Data use and training — stop by default

Provider data use is separate from access sharing. For every asset, check whether the provider uses account data for non-essential purposes and record the current observed setting, evidence, and decision.

- **Default off/opted out:** training or model improvement, ads personalization, analytics/behavioral profiling, non-service third-party data sharing (marketing, sale, or other non-essential sharing), public sharing, and AI chat/model history or connector data use.
- Enable a non-essential use only with a specific purpose, explicit owner approval, and a review date; document the benefit, risk, and accepted risk.
- Functional use that requires data processing (service delivery, security, fraud prevention, billing, backups, or shared household features) is a provider limitation, not a privacy win. Record it as accepted risk; never mark it `PASS` just because no toggle exists.
- Check the current official setting and policy; do not infer off from an old policy or article. A setting being off does not override a provider policy that still permits non-essential use.
- If a paid, business, or team tier changes data use, record it as an option and verify the terms; do not assume it is automatically safer.
- Do not paste sensitive or regulated data into an AI chat, agent, or connector unless the user understands the retention/training terms and accepts the risk. Use redacted summaries when possible.
- Provider-specific menus stay in source notes; the generic rule stays provider-neutral. Use [data use and training](../guides/01-accounts/data-use-and-training.md) for the per-account worksheet.

## Privacy controls

1. **Data minimization** — what data is collected/stored, why, sensitivity, and whether it is needed; include cloud sync, backups, provider logs, agent/connector history, and provider training/model improvement, ads, analytics, or third-party data use.
2. **Sharing/access** — OAuth/connected apps, app passwords/API tokens, sessions/trusted devices, delegated access, public links, extensions, third parties, named recipients; this is access sharing, not provider training/ads use.
3. **Retention/deletion** — how long data is kept, export/delete options, inactive/closed accounts, backups, recovery materials, legal/incident holds.
4. **Agent/automation** — tools/connectors, standing actions, confirmation requirements, logging/revocation; see `../guides/01-accounts/ai-assistants.md`.
5. **Access/recovery** — 2FA/passkeys/spare factors, session/token review, recovery graph, recovery contacts/backup kit/emergency access, lockout risk and restore tests. See `../guides/01-accounts/identity-recovery-graph.md` and `../guides/02-devices/session-and-token-review.md`.
6. **Incident/reporting** — revoke/rotate sessions/tokens/apps, check connected access, preserve evidence, report through official routes, preserve recourse/deadlines. See `../guides/06-incidents/fraud-account-takeover.md` and `legal-and-recourse.md`.

## How to use the control cards

- Choose the minimum acceptable control for low-impact assets; strong/strongest for high-impact or recovery-critical assets. For recovery loops, critical dependencies, and worst-case scenarios, apply the [security model](security-model.md) and [scenario playbooks](../guides/06-incidents/compromise-and-loss-scenarios.md).
- A deterministic check must have an observable pass condition; apply [finding-rules.md](finding-rules.md) for verdicts and `UNKNOWN` discipline.
- Test recovery/restore safely before removing fallback paths.
- Provider-specific menus go in a separate note; the core card stays provider-neutral.
- Record the check result, evidence reference, date, and next review in the private data directory.
- “Strongest” means strongest feasible for the asset, recovery need, and use — not maximum settings.
- Use [account-security-decisions.md](../guides/01-accounts/account-security-decisions.md) to turn these tiers into a per-asset proposed control set for user decision; declined controls are recorded accepted risks, not `PASS`.

| Asset class | Minimum acceptable | Strong / strongest feasible | Deterministic check (example) | Recovery / lockout note |
|---|---|---|---|---|
| Email/identity | Unique password-manager password + 2FA; recovery graph mapped; sessions/OAuth reviewed | Passkey/WebAuthn or TOTP with spare factor; strongest: hardware security key + backup key; recovery codes offline; sessions/tokens reviewed | 2FA method includes passkey/WebAuthn or TOTP; recovery email/phone verified; backup codes stored offline; forwarding/OAuth/app passwords/active sessions reviewed; circular recovery checked | Losing the only factor/recovery path can lock you out; test/verify recovery before removing fallback; passkeys do not stop stolen sessions |
| Finance / banks / UPI | Bank/payment app 2FA + transaction alerts; recovery current; mandate/autopay review | Passkey/device binding if offered; strongest: hardware key/device binding plus limits/alerts/dispute route recorded | Official settings: 2FA method, alerts/limits, recovery, active sessions/connected apps, UPI mandates/autopay; official dispute route + deadline recorded; no secrets recorded | Bank capabilities vary; do not assume passkey is available; fallback/SMS may be weaker; dispute windows vary by jurisdiction/provider |
| AI assistants/agents | Account 2FA; review OAuth/scopes/tools; least privilege; no standing payments/irreversible automation | Passkey/device binding; separate agent identity; scoped tokens; tested revocation | Inventory accounts/apps/scopes; OAuth/connected apps; tools/MCP; standing actions; unexpected agents | Revocation/reset can lock access; document recovery/contacts |
| Government ID (India) | Official app/site 2FA; review linked devices/sharing; no ID scans in repo | Passkey/security key if offered; least sharing; official reporting path | 2FA method; linked devices/sessions; sharing/access; recovery verified | Account recovery/ID theft may need official process; keep contacts |
| Digital property | Registrar/hosting/email 2FA; renewal/expiry check; inventory domains/aliases | Passkey/hardware key; domain lock/transfer lock; least DNS/hosting access | 2FA; expiry/auto-renew; registrant email current; DNS/hosting users; aliases | Registrar lockout/expiry can break recovery; keep recovery contacts/evidence |
| Password manager / emergency kit | Strong unique master password/passphrase + 2FA; emergency kit; device access review | Hardware key/passkey + spare factor; offline emergency kit; encrypted backup; recovery/emergency access tested | Manager 2FA; emergency kit current; recovery works; device sessions; spare factor/emergency access; no master password in repo | Loss/compromise can lock all credentials; test recovery before removing fallbacks; keep key/kit separate from device |
| Phone / computer | Device lock + encryption + current updates; supported OS | Strong: biometric/passcode + hardware-backed keystore/Secure Enclave/StrongBox if available; strongest: full-disk encryption + remote wipe + updates + minimal browser extensions | OS status: encrypted; recovery key stored separately; login required; auto-lock ≤ 5 min; OS support/EOL; updates current; remote-wipe test; secure notifications reviewed | Encryption/lock can cause lockout; recovery/backup and unlock path must exist; session/cookie theft can bypass sign-in |
| Backups | Encrypted backup + regular success; one offline copy; restore tested | Strong: 3-2-1 with offline/immutable copy; strongest: 3-2-1-1-0 + versioning + clean-device restore test + recovery materials backed up | Last success date; encryption on; restore test within 90 days; offline/immutable copy exists; backup account MFA; recovery materials/keys stored separately | “Backup exists” is not restorable; cloud sync is not backup; test restore without overwriting data or re-infecting clean devices |
| Router / home network | Unique admin password + WPA2/WPA3 + current firmware | Strong: remote admin off, WPS off, guest/IoT separation; strongest: WPA3/segmentation + current firmware | Admin password not default; remote admin off; Wi-Fi encryption; WPS off; firmware version vs vendor advisory/date | Some isolation/settings can break devices; record trade-offs and rollback |
| Health data | Portal/app 2FA; sharing/permissions reviewed | Strong: passkey/least-sharing; strongest: portal controls + export/delete/retention options | 2FA method; sharing/permissions; export/delete/retention options; review date | Access/revocation can affect caregivers; document official process |
| Smart home / IoT | Inventory + unique credentials/2FA + firmware | Strong: network isolation/least privileges; strongest: local control/segmentation/monitoring where feasible | Device inventory/unknown devices; default credentials; firmware; network/guest separation | Locks/cameras can affect safety/access; avoid changes that lock out emergency access |
| Shopping / subscriptions | Unique password/email + payment alerts | Strong: 2FA/virtual card; strongest: least card/limit/monitoring | Payment method, 2FA/alerts, subscriptions/renewals | Low impact usually; do not over-securitize at the cost of usability |
| Social accounts | Unique password/passkey + 2FA; recovery verified; linked apps/sessions reviewed | Strong: passkey/security key; strongest: least OAuth scopes + reviewed sessions | 2FA method; recovery email/phone; linked apps/OAuth; active sessions; unexpected changes | Recovery/linked-app changes can lock access; document official recovery path |
| Messaging | Unique account/phone recovery; 2FA where available; linked-device review | Strong: passkey/security key; strongest: reviewed linked devices + backup/recovery | Account/phone recovery; 2FA; linked devices; backup/E2EE settings; unknown sessions | Lost device/number can affect recovery; test recovery and keep contacts |
| Cloud storage | 2FA; review sharing/public links and connected apps; check provider data use/training/ads | Strong: passkey/least sharing + non-essential data use off; strongest: external-access review + retention/delete + session/token + data-use review | 2FA; shared/public links; external collaborators; connected apps; provider training/ads/analytics/third-party sharing setting; retention/delete options; active sessions | Sharing changes can expose data; document official revocation/recovery path; no opt-out means accepted risk, not PASS |
| Cross-cutting: data use/training/ads/third-party sharing | Disable non-essential provider data use; record observed setting or provider limitation | Strong: all non-essential data use off/opted out with evidence and review date; strongest: minimal data + off where available + review of policy/tier/third parties | Official data-use/privacy/training controls; model improvement; ads/analytics; third-party marketing/sale; AI chat/connector history; retention options; provider policy limitation | Essential processing may have no opt-out; record accepted risk; provider policy/terms change; do not infer off from old evidence |
| Cross-cutting: sessions/tokens | Review active sessions/trusted devices and OAuth grants; revoke unknown access | Passkeys/2FA + routine session/token review; strongest: short-lived tokens, least scopes, tested revocation, clean-device incident path | Sessions/trusted devices; OAuth scopes; app passwords/API tokens; refresh tokens; last sign-out/revoke; unexpected access | Revoking all sessions can lock you out; confirm recovery before mass revocation; tokens can bypass MFA |
| Cross-cutting: software/device supply chain | Official sources; minimal apps/extensions; supported software | Pin/lock dependencies; review updates/scripts; least permissions; vendor firmware updates; registry/VCS accounts protected by passkeys | Inventory apps/extensions/firmware/packages/hooks; sources/versions/update channel; permissions; EOL; last review | Compromised update/extension can bypass account controls; isolate/remove, rotate credentials/tokens, restore clean |
| Cross-cutting: legal/recourse | Record official provider/regulator dispute route and deadline | Record terms/ownership/inactive-account settings/data rights/AI-automation terms and verify dates | Rights/recourse register: jurisdiction, terms, dispute deadline, data rights, inactive-account settings, last verified | Terms/laws change; this is not legal advice; do not store full IDs/secrets |
| Cross-cutting: fraud readiness | Transaction alerts/limits; official contacts; family safe word/callback; report route | Strong: UPI mandate/card controls + recovery-scam awareness + household drill + near-miss review | Alerts/limits; mandates/autopay; callback/safe word; official contacts; recent drill; incident evidence | Scammers re-target victims; recovery agents/fees are red flags; report promptly |

## Check areas

- `security` — 2FA/passkeys, updates, encryption, device/app/supply-chain baseline, sessions/tokens.
- `privacy` — data collection, provider training/model improvement, ads/analytics, third-party data use, permissions, policy/retention understanding, provider/AI terms.
- `data_sharing` — access/sharing with people, apps, or third parties: OAuth/scopes/tokens, public links, extensions, named sharing; not provider training/ads use.
- `retention` — retention, export/delete, inactive accounts, backups, legal/incident holds.
- `agent_autonomy` — tools, standing actions, confirmation, revocation (where applicable).
- `recovery` — recovery graph, recovery paths, sessions/device access, lockout/revocation, restore tests, recourse routes.

Use `PASS`, `FAIL`, `UNKNOWN`, or `NOT_APPLICABLE` for each check per [finding-rules.md](finding-rules.md). Record an evidence reference, date, and `data_class` when applicable. A recorded check counts as coverage even if it is `NOT_APPLICABLE`.

## Limitations

- These are examples, not provider-specific instructions. Verify current options.
- A control can be “on” but ineffective: SMS-only 2FA, untested backups, encryption without a recovery path, a password manager on an unlocked device, a stolen session token, or cloud sync mistaken for backup.
- Terms and recourse matter when prevention fails; record the official route and deadline before an incident, not during one.
- “Best” is date- and context-dependent; record why and what would change it.

## Evidence

Keep evidence generic and time-stamped: settings status, counts, official page reference, command output. No secrets, full account/card numbers, ID scans, or PII-bearing screenshots. Keep runtime evidence in the private data directory outside the repo.

## Related

- [Asset register](../templates/asset-register.md) — master asset list and statuses.
- [Legal, terms & recourse](legal-and-recourse.md) — provider terms, dispute routes, and data rights.
- [Data use and training](../guides/01-accounts/data-use-and-training.md) — per-account provider data-use/training worksheet.
- [Sources](sources.md) — source list and key source index.
- [Identity & recovery graph](../guides/01-accounts/identity-recovery-graph.md) — recovery dependencies.
- [Sessions, tokens & OAuth](../guides/02-devices/session-and-token-review.md) — sessions and credentials.
- [Software & device supply chain](../guides/02-devices/software-supply-chain.md) — app/extension/package/firmware inventory.
- [Transport security](../guides/03-network/transport-security.md) — HTTPS/TLS, DNS, IPv6, VPN and ISP remote management.
- [Browser security](../guides/02-devices/browser-security.md) — extensions, profiles/sync, site permissions, sessions.
- [Crypto concepts](crypto-concepts.md) — plain-language grounding: metadata vs content, FDE scope, key custody, E2EE limits.
- [Minors & supervision](../guides/05-home-family/minors-supervision.md) — supervised/family accounts, blocked controls, graduation.
- [Home cameras](../guides/02-devices/home-cameras.md) — camera hardening, privacy zones, remote access.
- [Physical security](../guides/05-home-family/physical-security.md) — entry points, inventory, away mode, public-place habits.
