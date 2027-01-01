# Software & device supply chain

> No passwords, API keys, tokens, license keys or full device identifiers in this file. Use generic labels only.

## 1. Why it matters

A compromised app update, browser extension, package, plugin, firmware or hook can run with your access and bypass password/2FA controls. Keep the software you depend on small, sourced and reviewable.

## 2. Inventory

| Component | Type | Source / vendor | Version / update channel | Permissions / access | Keep or remove | Last reviewed | Next action |
|---|---|---|---|---|---|---|---|
| Phone | Device/os |  |  |  |  |  |  |
| Laptop | Device/os |  |  |  |  |  |  |
| Browser profile / extension | Browser |  |  |  |  |  |  |
| Password manager | App/service |  |  |  |  |  |  |
| Router firmware | Network |  |  |  |  |  |  |
| Smart-home firmware | IoT |  |  |  |  |  |  |
| Dev tools / package manager | Dev software |  |  |  |  |  |  |

Add only what you use. Remove components you cannot justify keeping.

## 3. Controls

- **Minimize:** remove unused apps, browser extensions, plugins, menu-bar utilities and one-off tools. Fewer components mean fewer update paths and permissions.
- **Browser extensions:** check permissions and site access; prefer "on click" or one-site access over all sites; keep banking/email/password-manager profiles as free of extensions as practical.
- **Source verification:** install from official stores or the vendor's official site; verify checksums/signatures where offered; avoid random download sites, portable binaries and fake "security/cleaner/VPN" tools.
- **Updates:** keep OS, browser, password manager and other security-critical software on supported versions and auto-update where appropriate. Track end-of-life dates for devices/router/IoT.
- **Code dependencies:** use lockfiles and pinned versions; review new dependencies and maintainers; avoid unnecessary packages; prefer package-manager controls that block or delay install scripts and newly published releases where available; do not run unknown remote install scripts piped into a shell.
- **Hooks and CI:** pre-commit hooks, CI actions and build scripts are executable code. Pin versions/commits, review permissions, keep tokens least-privilege and use passkeys/MFA on registry and VCS accounts.
- **Firmware/IoT:** use vendor updates, change default credentials, disable remote administration where not needed and isolate IoT on a guest/separate network.
- **Providers as supply chain:** password manager, cloud backup, registrar/DNS and password/secret-manager providers hold critical access. Review their security/terms and keep recovery independent where practical.
- **Repo supply chain:** the helper scripts in this project use only the Python standard library; still review anything you run and install hooks/dependencies only from trusted sources.

## 4. If a component may be compromised

1. Stop using/disconnect the component if malware or remote access is suspected; do not keep entering credentials.
2. Disable/remove the extension, app, package or hook; preserve version/evidence for reporting if safe.
3. Rotate credentials/tokens that the component could access; revoke sessions and connected apps. See `session-and-token-review.md`.
4. Run an official device scan/check from a clean source; review accounts for unusual changes.
5. Restore from a tested clean backup if needed; do not restore malicious files over a clean device.
6. Follow the incident card and reporting route if money or personal data is involved.

## 5. Evidence / notes

- Record generic component names, versions/status and last review dates; no secrets or full serial/IMEI/account identifiers.
- Keep dated notes/evidence in the private data directory outside the repo.
- Check the inventory at quarterly review and after a breach/compromise alert.

## 6. Related

- `apps-permissions.md` — app/extension inventory and permissions.
- `browser-security.md` — browser extension/profile/session audit detail.
- `phone-and-computer.md` — device baseline and lost-device steps.
- `session-and-token-review.md` — revoke sessions/tokens after exposure.
- `../06-incidents/incident-card.md` — quick incident response.
- `../../references/baseline-controls.md` — reusable controls.
- `../../references/legal-and-recourse.md` — provider terms, rights and recourse.

## Sources

- NCSC, Software supply chain attacks: check your dependencies: https://www.ncsc.gov.uk/blogs/software-supply-chain-attacks-check-your-dependencies
- ENISA, Technical Advisory for Secure Use of Package Managers: https://www.enisa.europa.eu/sites/default/files/2026-03/ENISA%20Technical%20Advisory%20-%20Package_Managers_Final.pdf
- CISA, Supply Chain Compromise Impacts Axios Node Package Manager: https://www.cisa.gov/news-events/alerts/2026/04/20/supply-chain-compromise-impacts-axios-node-package-manager
- Full source list: `../../references/sources.md`
