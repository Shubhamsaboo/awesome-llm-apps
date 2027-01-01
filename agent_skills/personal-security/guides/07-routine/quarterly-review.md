# Quarterly review (20–30 minutes)

Use this as a short check, not a full audit. Change one thing at a time.

## Backup & recovery

- [ ] Check that backups ran recently (last successful backup, not just last attempt).
- [ ] Test a small restore if you have not done so recently; check one offline/immutable copy and recovery materials.
- [ ] Confirm recovery email/phone and backup/recovery codes are still accessible.
- [ ] Review `../01-accounts/identity-recovery-graph.md` for new circular/single-point dependencies.
- [ ] Check device remote lock/wipe is still enabled.

## Devices & apps

- [ ] Install pending OS/app updates (including browsers — an outdated browser gets no security fixes).
- [ ] Remove unused apps/extensions; run the browser audit in `../02-devices/browser-security.md` (extensions, site permissions, sync devices, stored data).
- [ ] Review important app permissions (location, photos, contacts, accessibility/device admin).
- [ ] Check for unknown/unsolicited software or profile installs.
- [ ] On computers, confirm Secure Boot/TPM still enabled and disk encryption still on; on Windows check Memory Integrity.

## Accounts

- [ ] Check one important account’s second factor and recovery options.
- [ ] Run a password-breach check for key accounts (browser password checkup or a breach-notification service) and change any exposed credentials.
- [ ] Review one high-impact account’s active sessions, trusted devices, OAuth grants and tokens; use `../02-devices/session-and-token-review.md`.
- [ ] Remove connected apps/forwarding rules you do not recognise.
- [ ] Review unused apps/extensions and update sources; use `../02-devices/software-supply-chain.md`.
- [ ] Look for unused accounts/subscriptions to close or cancel.

## Network

- [ ] Check router firmware for updates.
- [ ] Review connected devices for anything unfamiliar.
- [ ] Confirm guest/IoT network and isolation are still configured.
- [ ] Check for router/admin settings that changed unexpectedly.
- [ ] Re-check transport settings per `../03-network/transport-security.md`: DNS provider/secure-DNS still as chosen, IPv6 firewall still on, remote management/WAN admin still off.

## Finance

- [ ] Review transaction alerts/statements for unusual activity (do not store statements here).
- [ ] Check shared/joint access: anyone new or unsure?
- [ ] Check auto-debits/mandates/subscriptions you no longer need.
- [ ] Confirm official contacts are still correct.

## Health & home

- [ ] Check health app/portal backup and sharing settings if they changed.
- [ ] Review smart-home device access/firmware for anything new or unknown; spot-check camera shared users, privacy zones and recording settings per `../02-devices/home-cameras.md`.

## Notes

What changed: ________________
Next action: ________________
Date: ________________
