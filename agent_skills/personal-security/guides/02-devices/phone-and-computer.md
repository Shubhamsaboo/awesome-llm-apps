# Phone & computer

> No passwords, PINs, OTPs or recovery codes in this file. Keep them in your password manager or on paper stored privately.

## 1. Device basics

- Use a screen lock: PIN/passcode, fingerprint or face unlock. Make it strong enough for your device and risk. For high-risk devices prefer a passcode over biometrics — a compromised fingerprint/face cannot be replaced, a passcode can.
- Turn on device encryption (usually automatic on modern phones/laptops; verify).
- Keep the OS and apps updated. Turn on automatic updates where available. Check restart recency — a device that never reboots accumulates stale state and deferred patches.
- Where a web version exists, prefer the browser over a dedicated app — fewer installed apps means a smaller permission and data surface. Check whether any installed app duplicates a service you only use in the browser.
- For devices left unattended (office, travel), check power settings: a full shutdown beats sleep for long absences.
- Keep the built-in antivirus/anti-malware protection enabled. Do not rely on one “cleaner” app or pop-up support.
- Use a standard user account for daily work on a computer where possible; use administrator rights only when needed. Where the OS allows, prefer a local account over a vendor cloud account (Microsoft/Apple/Google) unless you need its sync — every linked account is another recovery path and data destination.
- Protect devices physically: do not leave them in plain sight, lock them when away, and use cables/locks where appropriate. Check whether camera/microphone hardware covers are fitted where the device has them — a cheap physical control against casual activation.
- Treat the endpoint as the trust boundary: infostealers, session/cookie theft, keyloggers, screen capture, clipboard and remote-access tools can bypass account controls. Keep security updates current and remove unknown software.
- Check OS/app/firmware support dates (end-of-life) and keep the device supported; verify full-disk encryption is on and that the recovery key is stored separately from the device.
- List all user accounts on the device; each is an attack surface and a recovery path. Confirm every account is needed and secured.
- Check auto-login/unattended unlock: a device that boots straight to a desktop without authentication negates disk encryption.
- Keep browser profiles/extensions minimal for sensitive accounts; see `software-supply-chain.md` and `session-and-token-review.md`.
- Check OS/device data use with [data use & training](../01-accounts/data-use-and-training.md).
- On computers, check firmware-level state where visible: Secure Boot and TPM present/enabled (Windows: Windows Security > Device security; Linux: `mokutil --sb-state`, `/dev/tpm*`). These are usually on by default on modern hardware; if off, record it — they underpin disk-encryption and boot-integrity options. On Windows also check Memory Integrity/virtualization-based security and LSA protection where offered.
- Consider a BIOS/UEFI admin password to prevent boot-setting tampering — but record where recovery is possible; a forgotten firmware password can be difficult or impossible to reset.
- If dual-booting, each OS partition should be encrypted separately and the shared bootloader understood; a compromised OS can reach the other's data otherwise. Prefer a VM for occasional second-OS needs.
- Wi-Fi client settings: disable auto-join/"connect to open networks" and forget networks you do not use; use randomized MAC/private addressing where offered (note it can break some network logins).
- Carrier account: set a port-out PIN / SIM-swap protection if the carrier offers it, and know the official support path — SIM-swap defeats SMS-based 2FA.
- Watch for stalkerware/spyware: unexplained battery drain, unknown apps holding accessibility/device-admin rights, or monitoring software you did not install — check especially on shared or supervised devices.
- Swap/hibernation/pagefile can hold sensitive memory contents; full-disk encryption normally covers them, but verify rather than assume.
- Physical-access habits: do not leave devices unattended in public; shut down (not sleep) for extended unattended periods; use your own cables/chargers; a webcam cover is cheap protection. These matter most for travelers and shared spaces.
- Back up important data and test a restore. See [backups-recovery.md](backups-recovery.md).

## 2. Device classes — pick the row(s) that apply

Endpoints are not one device type. Audit each class present; the account-side and shell paths differ.

| Class | Shell path | Account-side path | Class-specific extras |
|---|---|---|---|
| Phone | ADB / wireless debugging (user-enabled, revoked after) | Play Store / App Store account, carrier account, Find My Device | SIM/line protection, app permissions, notification listeners |
| Laptop / desktop | Local terminal (native read-only commands) | Microsoft / Apple / Google account device lists, vendor portals | Full-disk encryption, user accounts, browser extensions, secure boot, OS support/EOL |
| Tablet | ADB or vendor equivalent | App store account | Same permission model as phone |
| TV / streaming | None typical → guided manual (on-screen menus) | Streaming/service accounts, TV vendor account | ACR/viewing-data settings, voice-assistant mute, profile separation, forgotten signed-in sessions |
| Console / e-reader / other | Rare → manual or vendor account | Device-maker account + linked services | Linked phone/app accounts, chat/social sessions on device |

Per-app permission detail lives in [apps-permissions.md](apps-permissions.md#mobile-specific-checks); audit boundaries in [apps-permissions.md](apps-permissions.md#audit-boundaries--what-to-check-vs-never-touch).

## 3. Collection paths — present as options, least effort first

- **A) Account-side online** — zero device access: store account library/subscriptions/payment methods, Find My Device / vendor device lists, carrier linked devices. Always attempt first.
- **B) Guided manual** — user reads settings screens and reports or shares redacted screenshots; use the [apps-permissions.md](apps-permissions.md#mobile-specific-checks) checklist as the script. For users who cannot or will not enable technical access.
- **C) Local device shell** — terminal on the audited computer, ADB for phones. Read-only commands only; boundaries per [apps-permissions.md](apps-permissions.md#audit-boundaries--what-to-check-vs-never-touch). Enabling debugging is itself a finding; revoke after.
- **D) Defer** — record as needs-user/deferred and continue other assets; never block the audit on device access.

Never assume the user knows ADB or developer options. If they pick C, give exact enable/disable steps; otherwise use B.

## 4. Network exposure (endpoint side)

Check all three directions before calling a device clean:

- **Inbound** — list listening services and interfaces (e.g. `ss -tlnp`, `netstat`, `Get-NetTCPConnection`). Localhost-only binding is fine; a service on all interfaces needs justification.
- **Outbound** — review established connections for unexpected destinations (unknown beacons, services you did not install).
- **NAT/forwarding** — check the router's port-forwards ([router-and-wifi.md](../03-network/router-and-wifi.md)). A localhost listener is not exposed if nothing forwards to it; verify both sides.

Remote-access services (SSH, RDP, VNC, Telnet, remote-support tools):

- First ask whether the service is needed at all — if not, disable it; zero surface beats hardened surface.
- If needed: prefer key-based auth; verify the key path works **before** disabling passwords; reload (not restart) the service; keep a break-glass session open while testing; record the change.
- Do not expose remote access to the internet without a specific need — prefer LAN-only binding or a VPN/mesh (e.g. Tailscale).

## 5. Apps and extensions

- Install apps only from official stores or the vendor’s official site.
- Review permissions: contacts, location, photos, microphone, camera, notifications, files, accessibility. Grant only what the app needs.
- Remove apps you do not use. Unused apps are still an attack surface and can hold data.
- Review browser extensions. Remove unknown or unused ones; they can read pages and data. See [browser-security.md](browser-security.md) for the full browser audit.
- Check whether an app asks for accessibility or device-admin permissions. Those are powerful; be very cautious.
- Do not install profiles/configuration profiles or “security” tools from pop-ups or messages.
- Mobile permission classes (notification listeners, camera/mic indicators, install-unknown-apps, device admin/accessibility) are detailed in [apps-permissions.md](apps-permissions.md#mobile-specific-checks).

## 6. Lost or stolen device

1. Use Find My / Find My Device / remote lock or wipe from a second device or official web portal.
2. Change the password for your email and any account accessible from the device, from a clean device.
3. Revoke sessions and trusted devices where possible.
4. Contact your carrier if the phone was lost/stolen; ask about SIM/line protection.
5. Report to police/local cybercrime portal if needed. In India, 1930 / cybercrime.gov.in for financial/cyber fraud.
6. Keep the device locked and do not erase it before preserving evidence if a crime is involved and the provider/police ask you to.

## 7. Repairs, resale and shared devices

- Before repair/resale: back up, sign out of accounts, remove device from Find My/activation lock where appropriate, and factory reset only after you understand the steps.
- Do not give someone your device passcode or your bank login. Use official guest/repair modes if available.
- On a shared device, use a separate profile/account for sensitive work. Avoid saving passwords or passkeys in someone else’s credential store.
- A private/incognito window does not make an untrusted device trustworthy.

## 8. Evidence / notes

| Device | Owner/use | Lock/encryption | OS / support until | Updates | Backup | Remote wipe / wipe test | Notes |
|---|---|---|---|---|---|---|---|
|  |  |  |  |  |  |  |  |

## 9. Related

- `software-supply-chain.md` — apps, extensions, firmware and update sources.
- `browser-security.md` — per-browser extensions, sync, permissions and sessions.
- `session-and-token-review.md` — sessions and tokens after device compromise/loss.
- `backups-recovery.md` — backup/restore and device recovery.
- `../06-incidents/incident-card.md` — lost/stolen/compromised device steps.

## Sources

- CISA, Project Upskill Checklist: https://www.cisa.gov/resources-tools/resources/project-upskill-checklist
- CISA, How to Protect the Data that is Stored on Your Devices: https://www.cisa.gov/resources-tools/training/how-protect-data-stored-your-devices

- Full source list: `../../references/sources.md`
