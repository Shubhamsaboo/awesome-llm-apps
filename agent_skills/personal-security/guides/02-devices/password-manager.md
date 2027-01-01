# Password manager & emergency kit

> Do not record the master password or recovery codes in this file.

Generic guidance; provider features vary.

## 1. Inventory

- Password manager/provider and who can access it.
- Emergency kit location, trusted contacts, and recovery/recovery-code process.
- Devices/browser extensions/apps used; whether the master password/passkey is unique and stored only in the manager/paper safe.

## 2. Protection

- Use a strong, unique master password/passphrase and the strongest available 2FA for the manager (passkey/security key where available), with a spare factor and tested recovery.
- Keep an offline emergency kit current; store it separately from the device where possible. Record where it is, never its contents.
- Review device access/sessions and remove unused extensions/apps; keep the browser extension limited to trusted sites and lock/auto-lock the vault.
- Keep the password manager and authenticator app as separate apps/accounts where possible — compromising one source shouldn't yield both factors.
- If cloud storage doesn't fit your threat model, an encrypted local vault is a valid alternative — record which model you use and why.
- Back up/export only in an encrypted form if needed, store the backup separately, and delete old exports securely. Test emergency access before relying on it.
- Do not put the master password, recovery codes or full credential lists in this repo or shared notes.
- Where a site forces security questions, record fictitious answers in the manager — real answers are findable online; treat them like passwords.
- Check manager data use with [data use & training](../01-accounts/data-use-and-training.md); the provider should not be able to read vault contents.
- Verify the zero-knowledge claim where possible: check the provider's security documentation for client-side encryption and named algorithms (e.g. Argon2id key derivation, AES-256); test the "forgot password" flow — if the vendor can recover your vault without a device-held recovery key, they hold keys that can decrypt it. For KeePass-family managers, confirm the KDBX4 format and Argon2id parameters in database settings.
- Map recovery dependencies and session/token revocation in `../01-accounts/identity-recovery-graph.md` and `session-and-token-review.md`.

## 3. Recovery / incident

- If the manager account is compromised, use official recovery/reset, revoke sessions/device access, and change affected credentials from a clean device.
- If the emergency kit is lost/compromised, follow the provider’s official recovery process and update the kit.
- Check accounts for unauthorized changes; report financial/data fraud where relevant.

## 4. Review

- Emergency kit current, recovery works, 2FA/device access, breach alerts, unused extensions.
- Spare factor/emergency access works; sessions/devices reviewed; manager recovery is not circular with the locked accounts.

## Related

- `../01-accounts/identity-recovery-graph.md` — recovery dependencies and single points.
- `session-and-token-review.md` — sessions, OAuth and tokens.
- `backups-recovery.md` — recovery materials and restore tests.
- `software-supply-chain.md` — extension/app supply chain.
- `../06-incidents/fraud-account-takeover.md` — incident sequence.
