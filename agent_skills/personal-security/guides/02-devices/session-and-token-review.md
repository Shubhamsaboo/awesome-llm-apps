# Sessions, tokens & OAuth review

> No passwords, OTPs, recovery codes, session cookies, OAuth tokens, API keys or personal data in this file.

## 1. Why this is separate

Passwords and 2FA protect the sign-in, but a stolen session cookie, refresh token or API key can act as you without a new sign-in. Treat sessions and tokens as credentials: review them, revoke them and keep the revocation path ready.

## 2. Review map

| Asset ID | Generic label | Where reviewed | Active sessions / trusted devices | Connected apps / OAuth scopes | App passwords / API keys | Last sign-out / revoke | Unexpected access? | Next action |
|---|---|---|---|---|---|---|---|---|
| A-001 | Email A |  |  |  |  |  |  |  |
| A-002 | Bank A |  |  |  |  |  |  |  |
| A-013 | Password manager A |  |  |  |  |  |  |  |
| A-016 | Cloud storage A |  |  |  |  |  |  |  |

Start with email, finance, password manager, cloud, social/messaging, government ID and AI/agent connectors. Use generic labels only.

## 3. Checklist

- Review active sessions/trusted devices, "remember me", sign-in alerts and recent security notifications.
- Review connected apps/OAuth grants and scopes; remove unused, unknown or overly broad access.
- Review app passwords, API keys, refresh tokens, personal access tokens and webhooks. Revoke unused ones.
- Check for unexpected forwarding/filters/delegated access or recovery/passkey changes; these often accompany takeover. See `../01-accounts/email-identity.md`.
- Check browser sync and extensions that can read pages or steal cookies; keep sensitive accounts in a cleaner browser profile where practical.
- Be alert to device-code/approval phishing: never enter a code or approve a prompt you did not start. Verify the site through the official app/site.
- Revoking all sessions or changing a password can lock you out if recovery is weak. Confirm recovery first and record the test. See `../01-accounts/identity-recovery-graph.md`.
- For high-impact accounts, look for re-authentication/step-up options for sensitive changes and new sign-in notifications.
- Inventory where credential material lives on the endpoint (read-only listing of existence/locations, never contents): SSH keys, git credential helpers, browser profile cookie/token stores, cloud CLI configs (`~/.aws`, `gh auth`, kubeconfigs). Each store is a theft target; record which exist and whether they are encrypted/locked.
- Use a clean device for cleanup if compromise is suspected. Do not trust a device that may be infected.

## 4. If a session/token may be compromised

1. Use a clean device and the official app/site.
2. Change the password if it may be known; revoke sessions/trusted devices and refresh tokens.
3. Remove unknown connected apps/OAuth grants, app passwords/API keys and forwarding/delegated access.
4. Check recovery email/phone, passkeys/authenticators and recent account changes.
5. Notify the provider and contacts if messages/payments may have been sent.
6. For money or data fraud, use the official bank/provider route and local reporting (India: 1930/cybercrime.gov.in). See `../06-incidents/fraud-account-takeover.md`.
7. Record timeline/actions in private data-directory notes; do not save tokens or screenshots with secrets.

## 5. Evidence / notes

- Record counts/status and official page references; no cookie values, token strings, recovery codes or PII screenshots.
- Keep dated evidence in the private data directory outside the repo.
- Re-check after a breach alert, unexpected login, lost device, provider change or suspicious message.

## 6. Related

- `../01-accounts/identity-recovery-graph.md` — recovery dependencies before revocation.
- `../01-accounts/email-identity.md` — email-specific recovery/forwarding/OAuth checks.
- `../01-accounts/social-messaging-cloud.md` — linked apps, sessions and cloud sharing.
- `../01-accounts/ai-assistants.md` — agent/OAuth/tool connectors.
- `../01-accounts/data-use-and-training.md` — provider data use/training/ads/third-party sharing (separate from access sharing).
- `../06-incidents/incident-card.md` — quick incident steps.
- `../06-incidents/fraud-account-takeover.md` — detailed takeover/fraud procedure.
- `../../references/baseline-controls.md` — reusable controls.
- `../02-devices/phone-and-computer.md` — endpoint/browser hygiene.
- `browser-security.md` — browser profiles, extensions, sync and site permissions.

## Sources

- NIST, Protecting online identity and access tokens from misuse (2026): https://www.nist.gov/news-events/news/2026/09/nist-finalizes-guidelines-protecting-online-identity-and-access-tokens
- Google Account, Make your account more secure: https://support.google.com/accounts/answer/46526
- CISA, Block and Reissue Tokens: https://www.cisa.gov/eviction-strategies-tool/info-countermeasures/CM0080
- Full source list: `../../references/sources.md`
