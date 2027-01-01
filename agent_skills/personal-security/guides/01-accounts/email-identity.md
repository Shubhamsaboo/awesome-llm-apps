# Email & identity

> No passwords, OTPs or recovery codes in this file. Keep them in your password manager or on paper stored privately.

Provider menus differ. Use the official app/site for every step.

## 1. Why email comes first

Your main email is often the recovery route for banks, shopping, social accounts and work. If someone controls it, they may be able to reset other accounts. Secure it before anything else.

## 2. Email security checklist

- Use a strong, unique password or a passkey. A password manager can generate and store it.
- Turn on the strongest second check available: passkey or security key, then authenticator app, then SMS as a fallback. Keep more than one authenticator/backup path; a synced passkey depends on the platform account/device ecosystem.
- Confirm recovery email and recovery phone are current and accessible to you; map recovery dependencies so the email does not depend on a circular or single-point route. A separate email account with its own sign-in/recovery is its own asset row; map any recovery loop and cascade. See `identity-recovery-graph.md`, `../../references/security-model.md`, and `../06-incidents/compromise-and-loss-scenarios.md`.
- Store backup/recovery codes somewhere safe, offline or in your password manager. Do not email them to yourself.
- Review **forwarding rules, filters, blocked addresses and delegated access**. An attacker can add forwarding to receive your mail silently.
- Review **connected apps/OAuth grants**, app passwords and API tokens; remove anything you do not recognise or no longer need. Treat sessions and tokens as credentials; a stolen session can bypass 2FA. See `../02-devices/session-and-token-review.md`.
- Check account-wide provider data use and retention with [data use & training](data-use-and-training.md).
- Review active sessions/sign-ins. Sign out devices you do not use; check for unexpected passkey or recovery changes.
- Check whether app passwords or less secure sign-in are still enabled; remove them if you do not need them.
- Keep your phone and computer locked and updated. The email account is only as strong as the devices that access it.
- Do not use the same password across email, banking and social accounts.
- Use a unique alias per service where the provider supports it (aliases, +tags, or a custom domain) — a breach or spam flood then exposes one relationship, not your main address.

## 3. Phishing and suspicious messages

- Do not click links or open attachments in unexpected messages. Go to the official app/type the official site yourself.
- Treat display names and caller ID as unverified. A familiar name does not prove the sender is real.
- Be suspicious of urgency, “your account will be closed”, payment requests, login prompts, QR codes and “support” calls.
- If you already clicked or entered credentials: change the password from a clean device, sign out other sessions, check forwarding/connected apps, and follow the incident steps in `../06-incidents/fraud-account-takeover.md`.
- In India, report financial fraud to 1930 / cybercrime.gov.in. For non-financial account takeover, use the provider’s official account-recovery/reporting route.

## 4. Identity and old accounts

- List important accounts: email, banking, UPI, government, social, shopping, cloud, work/school. Use a generic label for the password-manager entry.
- Close or delete accounts you no longer use, after checking recovery dependencies and any saved data.
- Check breach alerts if your provider or password manager offers them. A breach alert is not proof that your account was misused; verify through the official service.
- Keep a recovery plan: who can help, where recovery codes are, and how to reach each provider. Do not store secrets in this folder.
- Use `identity-recovery-graph.md` to find circular recovery, shared phone/device dependencies and emergency/inactive-account access.

## 5. If an account is taken over

Use the provider’s official account-recovery/security flow. From a clean device: change the password, revoke active sessions, remove forwarding rules/delegated access/unnecessary connected apps, and check recovery email/phone. Add or confirm a strong second factor.

See `../06-incidents/fraud-account-takeover.md` for the full incident sequence, reporting and follow-up. If money or personal data was involved, contact the bank/payment provider and use the local reporting route (1930/cybercrime.gov.in in India; IC3/IdentityTheft.gov in the US where relevant).

## Related

- `identity-recovery-graph.md` — account recovery dependencies and single points of failure.
- `../02-devices/session-and-token-review.md` — sessions, OAuth, app passwords and tokens.
- `../02-devices/password-manager.md` — password manager and emergency kit.
- `../06-incidents/fraud-account-takeover.md` — takeover/fraud procedure.

## Sources

- Google Account, Make your account more secure: https://support.google.com/accounts/answer/46526
- Google Account, Advanced Protection Program: https://support.google.com/accounts/answer/7519408
- NCSC, Passkeys: what you need to know: https://www.ncsc.gov.uk/passkeys
- OWASP, Passkey Security Cheat Sheet: https://cheatsheetseries.owasp.org/cheatsheets/Passkey_Security_Cheat_Sheet.html

- Full source list: `../../references/sources.md`
