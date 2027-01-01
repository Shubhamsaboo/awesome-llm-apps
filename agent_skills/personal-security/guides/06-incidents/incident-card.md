# Incident card (one page)

> No passwords, PINs, OTPs or recovery codes in this file. Use official contacts only.

Keep this on paper/phone so it is available when a device is lost or compromised.

## First 10 minutes

1. **Is something happening now?** If money is moving, access is being taken over, or a device is missing, act first; do not finish a checklist.
2. **Stop the action.** Do not pay, approve, install, or keep clicking. If remote access was granted, disconnect/close it if safe.
3. **Call the official channel.** Bank/payment provider official number; email provider; carrier; device manufacturer/find-my service. Do not use a number from the suspicious message.
4. **Report.** In India: 1930 / cybercrime.gov.in for financial/cyber fraud. In the US: bank first, then IC3/IdentityTheft.gov as relevant.
5. **Preserve evidence.** Screenshots, messages, call logs, transaction IDs, report numbers — without sharing secrets publicly.
6. **Change credentials from a clean device** if advised. Revoke sessions/connected apps. Check forwarding rules.
7. **Keep a timeline** of what happened, what you did, and what the official channel said.

## Quick scenarios

| Scenario | First steps |
|---|---|
| Lost phone | Remote lock/wipe; change email/bank passwords from clean device; contact carrier; report if needed |
| Stolen wallet/cards | Freeze/block cards; call bank; report 1930/cybercrime.gov.in; monitor |
| Account takeover / stolen session | Change password from clean device; revoke sessions/trusted devices/tokens; remove OAuth/app passwords; check forwarding/recovery/passkeys; notify provider; report |
| Compromised recovery / secondary email | Treat linked accounts as at risk; contain both emails; revoke sessions/tokens/OAuth/forwarding; break any recovery loop; verify with independent break-glass; use official provider flow |
| Money moved | Bank first; ask recall/reversal/freeze; report; keep records; change passwords from clean device; review UPI mandates/autopay |
| Recovery/refund scam | Stop; do not pay an upfront fee or share screens/OTPs; use official bank/1930; report follow-up contacts |
| Malware/ransomware | Disconnect from network if advised; do not pay impulsively; use official guidance; restore from tested backup if appropriate |
| Misdirected email | Ask recipient to delete/not act; change password if account may be compromised; check sent items |
| Accidental deletion | Stop using device; check backups/recovery; avoid overwriting; restore/test |
| Router lockout | Use wired connection; check config backup/reset procedure; ISP support |
| AI voice/deepfake family emergency | Verify via a known number/separate channel; don't use the number from the message; no money/codes; call bank/family; report |
| QR phishing/misdirected QR | Don't scan unknown QR; check payee/amount; if paid, bank/1930; preserve QR/message |
| Screen-share/remote-access support | End session; don't share screen/OTP/remote access; use official app; change credentials from clean device; report |

## What not to do

- Do not use contact details from the suspicious message.
- Do not share OTPs, PINs, passwords or recovery codes with anyone, including “support”.
- Do not pay a ransom or a “recovery” service on impulse.
- Do not factory wipe a device before preserving evidence if a crime is being reported and the provider/police ask you to wait.
- Do not assume one password change fixes everything; check sessions, OAuth grants, tokens, forwarding, connected apps and devices.
- Do not pay a “recovery agent” or second fee; report the original and follow-up contacts to the official bank/portal.

## Detailed steps

See `fraud-account-takeover.md` for the full procedure and follow-up; see `compromise-and-loss-scenarios.md` for recovery-root, cascade, and loss scenarios. For sessions/tokens, see `../02-devices/session-and-token-review.md`; for recovery dependencies, see `../01-accounts/identity-recovery-graph.md`; for disputes/data rights, see `../../references/legal-and-recourse.md`.
