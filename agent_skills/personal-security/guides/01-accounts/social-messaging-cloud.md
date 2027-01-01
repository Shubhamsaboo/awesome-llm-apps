# Social, messaging & cloud accounts

> No passwords, OTPs, recovery codes, OAuth tokens, API keys or personal data in this file.

## 1. Inventory

- Social accounts: profile, sign-in providers, linked apps, recovery email/phone, 2FA, active sessions.
- Messaging: phone number/email, linked devices, backup, end-to-end encryption settings, unknown sessions, account-recovery contacts.
- Cloud storage: account, provider, shared links/public links, external collaborators, connected apps, device access, retention/delete options.

## 2. Protection

- Use a unique password/passkey and the strongest available 2FA; review recovery email/phone.
- Review connected apps/OAuth scopes and remove anything unused or unrecognized.
- Review active sessions/sign-in devices; sign out unknown devices.
- For cloud storage, check public/shared links, external guests, app passwords and desktop/mobile sync access.
- Strip metadata (location, device, timestamps) from photos/files before posting publicly where the platform allows.
- Check provider data use and retention for each account with [data use & training](data-use-and-training.md).
- For messaging, review linked devices and recovery/backup settings; do not assume disappearing messages erase all copies.
- Check whether message backups are end-to-end encrypted. Many messaging apps encrypt messages in transit but store cloud backups unencrypted — know which applies before relying on the backup. Prefer providers with encrypted backup options and enable them where offered.
- For sensitive contacts, verify safety numbers/key fingerprints where the app supports it, and keep security-code-change notifications on.
- Prefer messengers with forward secrecy and actively maintained open protocols; treat links in messages with suspicion — verify the sender before opening.
- Keep recovery/backup material in the password manager or a safe physical place, not this file.
- Close/delete accounts and revoke app access when no longer needed, after checking recovery dependencies.

## 3. If an account is taken over

1. Use the provider’s official recovery/security flow from a clean device.
2. Change the password/revoke sessions, remove connected apps/forwarding where applicable, and re-check recovery options.
3. Check for forwarding rules, new linked devices, changed recovery details or unexpected payments/sends.
4. Notify contacts/provider if needed; report financial or identity fraud through the official local channel (for example 1930/cybercrime.gov.in in India).
5. Record what changed and the next action; do not store secrets in this folder.

## Sources

- Google Account, Make your account more secure: https://support.google.com/accounts/answer/46526
- CISA, Individuals and Families: https://www.cisa.gov/audiences/individuals-and-families

- Full source list: `../../references/sources.md`

## Related

- Asset register: `../../templates/asset-register.md`
- Email/identity: `email-identity.md`
- Incident card: `../06-incidents/incident-card.md`
