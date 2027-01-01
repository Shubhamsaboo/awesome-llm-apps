# Domains, aliases & websites

> No account credentials, registrar login details or personal data in this file.

Use official registrar/hosting dashboards; this is not legal advice.

## 1. Inventory

- Domains, email aliases and websites you own/control.
- Registrar/hosting/email provider, account owner, renewal/expiry, auto-renew status.
- Where DNS/hosting/email routing is managed; who has access; aliases and forwarding.
- What recovery depends on: registrant email, phone, domain/DNS access, payment method.

## 2. Protection

- Use the strongest available 2FA on registrar/hosting/email accounts; keep recovery email/phone current.
- Enable auto-renew only if the payment method is reliable; otherwise calendar a renewal check.
- Review DNS/hosting access and remove unused users/aliases; use domain lock/transfer locks if offered.
- Check registrar/hosting data use and retention with [data use & training](data-use-and-training.md).
- Avoid shared passwords; keep credentials in the password manager/secret store.
- If you send or receive email on your own domain, configure SPF, DKIM and DMARC records so others cannot spoof mail from your domain. Start with monitoring (`p=none`), then move to quarantine/reject after reviewing reports.
- If you own domains, monitor Certificate Transparency logs (free monitors exist) for certificates issued to your domain — unexpected issuance can signal mis-issuance or compromise.

## 3. Recovery / incident

- If registrar/hosting access is lost, use official account recovery/domain transfer/support; keep invoices/proof of ownership.
- If a domain is expired, suspended or hijacked, act quickly through the official registrar/hosting channel; keep records.
- If email aliases/websites are used for recovery, fix the root cause first; check other accounts relying on them.

## 4. Review

- Expiry/auto-renew, renewal payment, 2FA, DNS/hosting access, aliases, unexpected changes.
