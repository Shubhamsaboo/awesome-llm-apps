# Fraud & account takeover

> No passwords, OTPs or recovery codes in this file.

This is general incident guidance, not legal advice. Use official contacts and your bank’s instructions.

## 1. Immediate triage

Ask: Is money moving? Is an account being accessed? Is a device missing? Is someone remotely connected to my device? Is this a fake support call?

If money is moving or access is being taken over, act now. Contact the bank/provider through the official app or a number you already have.

## 2. Account takeover steps

1. From a clean device, change the password for the affected account. If you cannot log in, use the provider’s official account-recovery flow.
2. Revoke active sessions and trusted devices; treat session cookies, OAuth grants, app passwords and refresh/API tokens as credentials too. Removing an app may not revoke a stolen session.
3. Review and remove forwarding rules, filters, delegated access, app passwords and connected apps/OAuth grants.
4. Check recovery email/phone and update if an attacker changed them. Check passkeys/authenticators for unknown additions. Add a strong second factor (passkey/security key/authenticator) only after confirming recovery will not lock you out.
5. Change the same password anywhere it was reused.
6. Notify the provider. If financial data/money was involved, contact the bank/payment provider.
7. In India, report financial/cyber fraud to 1930 / cybercrime.gov.in. In the US, consider IC3 (ic3.gov) and IdentityTheft.gov for identity theft.
8. Keep a timeline and evidence. Follow up with the official channel; check the account again after a period.

## 3. Fraud / money movement

1. **Golden hour:** if money is moving or was just sent, call the bank/payment provider immediately through the official app or number already on your card/statement. Ask to freeze/block the account/card and recall/reverse the payment. Do not wait to finish a checklist.
2. Report to 1930 / cybercrime.gov.in in India. Keep the acknowledgement number and file the formal report if required. Report promptly; bank/payment dispute windows and liability rules vary, so ask the bank for the exact deadline.
3. From a clean device, change email/bank passwords, revoke sessions/apps/tokens, and check forwarding/connected apps.
4. If SIM/phone is involved, contact the carrier about SIM swap/port-out protection.
5. Check other accounts for unusual activity, especially those using the same email/phone recovery.
6. Review UPI mandates/collect requests/autopay and card controls; disable anything you did not authorise.
7. Keep records: times, amounts, accounts (generic labels), messages, call logs, report/acknowledgement numbers. Do not send OTPs/PINs or install remote-support software at a caller's request.
8. If identity theft is suspected, follow the relevant credit/identity process for your country. In the US, IdentityTheft.gov, fraud alerts/credit freezes and credit reports are relevant; in India, start with the bank and 1930/cybercrime.gov.in.

## 4. SIM-swap / phone-number risk

- Contact your carrier about port-out/SIM-swap protection and account PIN/password.
- Do not rely only on SMS codes for important accounts. Use passkeys/authenticator apps where possible.
- If you lose service unexpectedly or get a SIM-change notice, contact the carrier immediately using an official number.

## 5. Modern scam patterns

- **AI voice/deepfake family emergency:** verify via a known number/separate channel; never use the number from the message; don't send money/codes; contact the bank/family; report.
- **QR phishing:** unknown QR; check payee/amount; if paid, bank/1930; keep QR/message.
- **UPI collect/mandate scams:** reject unexpected collect requests; never approve a mandate you did not start; review active mandates/autopay; remember receiving money never requires entering a PIN or approving a request.
- **Fake jobs/investment/refund/loan apps:** stop before paying a fee or installing an APK/remote-access app; verify the employer/lender through official channels; report to bank/1930.
- **Screen share/remote access:** disconnect/close the session; don't share OTP/PIN/remote access; change credentials from a clean device; report.

## 6. Payment safety plan

- Keep transaction alerts on and set sensible daily/per-transaction limits where your bank/UPI app allows.
- Use virtual/single-purpose cards or lower-limit cards for online shopping where practical.
- For large or unusual payments, verify the payee/recipient by callback to a known number or a second person; use a family safe word/verification question for urgent requests.
- Review auto-debits/mandates/subscriptions regularly; remove anything unused.
- Never share OTP/PIN/passwords/recovery codes, screens or remote access with a caller/message; hang up and use the official app/number.
- Keep official bank/provider contacts in `../../templates/official-contacts.md` and verify from the official app/site, not search ads or messages.

## 7. Recovery scams and re-victimisation

- Be wary of anyone who contacts you offering to recover lost money, hack an account, or “verify” a refund for an upfront fee. Use the official bank, police/cybercrime portal and regulator route.
- Do not pay a second “recovery” or “release” fee; do not share screens/OTPs with a recovery agent.
- Report follow-up scam contacts and keep records; do not engage.
- Tell your bank/family if you are being pressured or re-targeted; scammers often return after a loss.

## 8. Malware / remote access

- If someone has remote access to your device, disconnect from the network if advised, close the session, and use official incident guidance.
- Do not install “cleanup” or “recovery” software recommended by an unsolicited caller.
- Change passwords from a clean device if credentials may have been exposed.
- Back up only after checking for malware; a backup can carry malware. Scan/restore carefully.

## 9. Follow-up

- Check statements/alerts for several weeks.
- Review recovery options, connected apps and forwarding rules again.
- Update your incident card and routine notes.
- If the same person/group is contacting you, keep records and report; do not engage.

## Related

- `incident-card.md` — one-page quick response.
- `compromise-and-loss-scenarios.md` — recovery-root, cascade, and loss playbooks.
- `../01-accounts/identity-recovery-graph.md` — recovery dependencies and emergency access.
- `../02-devices/session-and-token-review.md` — revoke sessions, OAuth grants and tokens.
- `../../references/legal-and-recourse.md` — dispute/complaint routes and data rights.
- `../../templates/official-contacts.md` — official contacts.

## Sources

- FBI/IC3, Account Takeover: https://www.ic3.gov/CrimeInfo/AccountTakeover
- FBI, Account Takeover Fraud via Impersonation of Financial Institution Support: https://www.fbi.gov/investigate/cyber/alerts/2025/account-takeover-fraud-via-impersonation-of-financial-institution-support
- National Cyber Crime Reporting Portal / 1930: https://www.cybercrime.gov.in/
- IdentityTheft.gov, Recovery Steps: https://www.identitytheft.gov/Steps

- Full source list: `../../references/sources.md`
