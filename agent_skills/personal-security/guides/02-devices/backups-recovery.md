# Backups & account recovery

> Do not store backups, recovery codes or secrets in this folder. Keep encrypted backups offline/offsite and recovery codes in your password manager or a safe physical place.

## 1. What matters

Back up data you cannot easily recreate: photos, documents, financial/tax records, medical records, contacts, notes, device messages, and recovery material. A backup is not proof of recovery until you have tested a restore.

Define for critical data how much loss is acceptable (last backup age) and how fast you need it back. Prioritise identity/recovery and financial/health records over easily recreated files.

## 2. Simple backup plan

Aim for multiple copies: **3 copies, 2 media types, 1 off-site, 1 offline/immutable where practical, and 0 untested restores**. Keep at least one copy disconnected from your daily device/network so ransomware, sync errors or account takeover cannot delete every copy.

| Data | Source device/account | Copy 1 | Copy 2 | Copy 3 | Cadence | Last restore test | Notes |
|---|---|---|---|---|---|---|---|
| Photos |  |  |  |  |  |  |  |
| Documents/finance |  |  |  |  |  |  |  |
| Messages/contacts |  |  |  |  |  |  |  |
| Device settings/apps |  |  |  |  |  |  |  |

- Encrypt backups. Keep encryption keys/passwords separate from the backup and from the device it protects.
- Know where encryption happens: provider-managed (server-side) encryption still lets the provider read your data; client-side encryption (encrypt before upload, e.g. restic/borg/age) does not. For sensitive backups, prefer client-side encryption.
- The encryption key is the backup's real backup: store it in the password manager plus an offline copy, and test that you can decrypt with the stored key — not just that files upload.
- An external drive that is always connected is not a full backup against ransomware or accidental deletion.
- Cloud sync is not the same as backup: deleting/corrupting a file can sync everywhere. Use versioned/immutable or offline copies for critical data.
- Cloud backups are useful, but understand who can access them and whether MFA/passkeys and recovery are strong. A compromised cloud account can delete backups.
- Check cloud backup provider data use and retention with [data use & training](../01-accounts/data-use-and-training.md).
- Automate where possible, but check that the job actually runs. “Last successful backup” is different from “last attempted”.
- Test restore from a clean device; do not restore malware or overwrite good data. Scan backups if malware/ransomware is suspected.
- Enabling full-disk encryption on a device already in use (e.g. LUKS migration) is a project, not a toggle: plan for reboot, backup-first, and recovery-key storage. Record it as a planned action with its migration risk, not a quick fix.

## 3. Account recovery

- Keep recovery email/phone current and map dependencies in `../01-accounts/identity-recovery-graph.md`.
- Store backup/recovery codes in a password manager or on paper, not in email/photos/chat.
- Use more than one second factor where possible (e.g. passkey/security key plus authenticator), and keep a spare in a safe place. Know whether a passkey is synced or device-bound.
- Test recovery before you need it: sign in from another device where safe, or follow the provider’s recovery test.
- For important accounts, know the official recovery process and how long it takes.
- Review sessions/OAuth tokens after recovery or suspected compromise; see `session-and-token-review.md`.

### Recovery materials

| Material | Where stored | Backup copy | Access / test | Last checked | Next action |
|---|---|---|---|---|---|
| Password-manager emergency kit |  |  |  |  |  |
| Account recovery codes |  |  |  |  |  |
| Authenticator backup / spare factor |  |  |  |  |  |
| Hardware security key spare |  |  |  |  |  |
| Device encryption recovery key |  |  |  |  |  |
| Cloud/backup account recovery |  |  |  |  |  |
| Trusted contact / inactive-account access |  |  |  |  |  |

Record where the material is, not the secret itself. Keep the emergency kit independent from the device/account it unlocks where practical.

## 4. Device recovery / remote wipe

- Enable Find My / Find My Device / remote lock and wipe.
- Know how to use it from another device or the official web portal.
- Before sending a device for repair/resale, back up, sign out, remove activation/device lock where appropriate, and factory reset per the manufacturer’s instructions.
- If a device is lost/stolen, use remote lock/wipe, change passwords for accounts on it, and contact your carrier if needed.

## 5. Test restore

- Restore a small, non-critical file first, then a full backup where practical.
- Test from a clean device/offline copy where possible; do not overwrite good data until restore is verified.
- Check that the restored files open and are complete.
- Record the date and result. If the test fails, fix the backup before relying on it.
- Test at least quarterly; record restore tests and recovery-material checks in private data-directory notes.

## 6. Related

- `../01-accounts/identity-recovery-graph.md` — recovery dependencies and single points of failure.
- `password-manager.md` — password manager and emergency kit.
- `session-and-token-review.md` — revoke sessions/tokens after compromise.
- `../06-incidents/incident-card.md` — lost device/ransomware quick steps.

## Sources

- CISA, How to Protect the Data that is Stored on Your Devices: https://www.cisa.gov/resources-tools/training/how-protect-data-stored-your-devices
- CISA, Project Upskill Checklist: https://www.cisa.gov/resources-tools/resources/project-upskill-checklist
- CISA, Back Up Business Data: https://www.cisa.gov/audiences/small-and-medium-businesses/secure-your-business/back-up-business-data
- CISA, #StopRansomware Guide: https://www.cisa.gov/stopransomware/ransomware-guide

- Full source list: `../../references/sources.md`
