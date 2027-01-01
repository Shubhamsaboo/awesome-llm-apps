# Browser security

> No passwords, cookies, tokens, history or personal data in this file. Browser names differ; menus move — use the equivalents in each browser you audit.

Browsers are the largest attack surface on a personal device: extensions can read pages, saved sessions act as you without a password, and a compromised or abandoned browser receives no fixes. Audit each browser installed; do not assume one "main" browser covers the rest.

## 1. Inventory

| Browser | Profile(s) | Signed-in sync account | Extensions count | Last version check | Notes |
|---|---|---|---|---|---|
|  |  |  |  |  |  |

- Note every installed browser, not just the default. Each keeps separate passwords, cookies, sessions and extensions — sprawl multiplies exposure.
- Check each browser is a currently supported version with updates enabled (browser menu > About/Settings). An end-of-life browser receives no security fixes.

## 2. Extensions — the biggest browser risk

Compromised, sold or abandoned extensions can read pages, steal sessions and push malicious updates. Extension stores have seen real takeovers of popular extensions.

- Remove any extension not used in the last few months. Unused extensions still run with their permissions.
- For each remaining extension, review its permissions/site access. Prefer extensions limited to specific sites or "on click" access over "read and change data on all websites". Be wary of permissions like browsing-history access, native messaging, debugger or all-tabs access unless the extension's purpose clearly needs them.
- Check the extension's last-updated date and publisher; avoid unmaintained or obscure "free VPN/ad-blocker/cleaner" extensions.
- When an extension updates and asks for new permissions, re-review before accepting.
- Keep extensions minimal in profiles used for banking, email or password management — ideally none.

## 3. Profiles & sync

- Review what the sync account carries: passwords, history, open tabs, extensions, settings, payment data. Syncing spreads whatever is in the browser — including a malicious extension — to every device.
- Prefer a dedicated password manager over browser-saved passwords; if browser passwords are kept, enable the strongest available protection (e.g. on-device encryption where offered) and unique master credentials.
- Use separate profiles where work/personal or high/low-trust browsing should not mix; remember profiles share the same underlying browser risks.
- Review synced/signed-in devices periodically and remove ones you no longer own or recognize.

## 4. Site permissions & stored data

- Review per-site permissions (camera, microphone, location, notifications, pop-ups) in browser settings; default to ask/deny and grant only where a service genuinely needs it. Notification permission is commonly abused for spam/phishing.
- Review stored site data/cookies periodically; remove data for sites you do not recognize. Blocking third-party cookies is a low-cost privacy win.
- Clear browsing data after using shared or public computers.

## 5. Transport & safe-browsing settings

- Enable HTTPS-only/always-secure-connections mode and Safe Browsing/standard protection — see [transport-security.md](../03-network/transport-security.md).
- Enable secure DNS (DoH) in the browser if the system-level DNS is not already encrypted; be aware it bypasses network-level DNS controls such as parental filtering.
- Check WebRTC settings — it can expose local/public IP even behind a VPN; disable it or use a mode/extension that prevents leaks.
- Check whether tracking-parameter stripping or a tracker blocker is in use — optional, low-cost privacy win.
- Keep download warnings and dangerous-file protections on; disable automatic downloads where offered and do not bypass "uncommon/dangerous file" warnings. Only download from official sources.

## 6. Sessions, private mode & passwords

- Browser-level session/token review lives in [session-and-token-review.md](session-and-token-review.md); check account device lists (email, cloud, password manager) for unrecognized sessions and revoke them.
- Private/incognito windows hide local history from others on the device only — they do not hide activity from the ISP, employer, websites or accounts you sign into, and they do not stop malware. Do not treat them as a security boundary on untrusted devices.
- Enable breach/password-check alerts where the browser offers them; run the check quarterly.

## 7. Review cadence

- Monthly: browser updates, account device/session lists, password breach check.
- Quarterly: extension audit, site permissions, stored site data, synced devices.
- After any suspicious extension prompt, unexpected sign-in alert or shared-device use: repeat the relevant checks.

## 8. Related

- [session-and-token-review.md](session-and-token-review.md) — sessions, cookies-as-credentials, revocation.
- [software-supply-chain.md](software-supply-chain.md) — extension/app supply-chain controls.
- [apps-permissions.md](apps-permissions.md) — permission review pattern shared with mobile.
- [transport-security.md](../03-network/transport-security.md) — HTTPS/DNS layer.
- [phone-and-computer.md](phone-and-computer.md) §4 — endpoint network exposure.

## Sources

- CISA, Evaluating Your Web Browser's Security Settings: https://www.cisa.gov/audiences/small-and-medium-businesses/secure-your-business/evaluating-your-web-browsers-security-settings
- EFF, Cover Your Tracks / Surveillance Self-Defense: https://coveryourtracks.eff.org/ , https://ssd.eff.org/
- NIST SP 800-114r1 (telework/BYOD user guidance): https://csrc.nist.gov/pubs/sp/800/114/r1/upd1/final
- OWASP, Browser Extension Vulnerabilities Cheat Sheet: https://cheatsheetseries.owasp.org/cheatsheets/Browser_Extension_Vulnerabilities_Cheat_Sheet.html

- Full source list: `../../references/sources.md`
