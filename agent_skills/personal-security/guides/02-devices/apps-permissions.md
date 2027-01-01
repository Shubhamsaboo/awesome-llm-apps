# Apps, permissions & extensions

> No account passwords or one-time codes in this file.

## 1. App inventory

| App/service | What it is for | Permissions it has | Last used | Keep / remove | Notes |
|---|---|---|---|---|---|
|  |  |  |  |  |  |

Include phone apps, desktop apps, browser extensions and cloud services. Remove anything you do not use.

## 2. Permission checks

- Grant only the permission the app needs: contacts, location, photos, microphone, camera, files, notifications, calendar, health, accessibility/device admin.
- Accessibility and device-admin permissions are powerful. Be very cautious; do not grant them to an unknown app.
- Review location settings: precise vs approximate, background vs only while using, and whether location is needed at all.
- Review photo/file access. Use selected/limited access where the app supports it.
- Review microphone/camera and notifications. Turn off what you do not need.
- Check whether an app can see or use data you would not want shared. Read the privacy policy/terms, especially for health, finance and identity apps.
- Check app/service data use with [data use & training](../01-accounts/data-use-and-training.md).

## 3. Mobile-specific checks

- **Notification access (listener), not just notifications.** An app granted *notification access* can read all notifications — including OTPs and message previews. Review Settings → Notifications → Notification access / Special app access; remove anything unrecognized. Distinguish this from apps merely *posting* notifications.
- **Camera/microphone privacy.** Check which apps hold camera/mic permission, whether any use it in the background, and whether indicators/pause-access are enabled (Android 12+). Review approximate-vs-precise location and "allow all the time" grants per app.
- **Install unknown apps.** This is granted per-app, not globally. Audit Settings → Apps → Special access → Install unknown apps; anything allowed to sideload outside the official store is a finding.
- **Developer options / USB debugging.** Check whether Developer options and USB debugging are enabled. Left-on debugging is an attack surface; if it was enabled for development, plan to disable it after the audit. OEM unlocking should be off on a daily-driver device.
- **Granted vs used.** A permission grant is not usage. Where the platform exposes it (Android `appops`/permission usage), check which apps actually exercised sensitive permissions recently — held-but-unused permissions are still risk; used-but-denied may break legitimate apps.
- **Device admin & accessibility.** Audit Settings → Security → Device admin apps and Accessibility services. These can override other apps and are the most abused permission classes by malware.
- **Accounts on device.** List which accounts are signed into the device (Settings → Accounts); each is a recovery path and a data-sync surface.
- **Private spaces.** Note secure folders/private photo spaces (e.g. Secure Folder) — their contents are outside normal backup/export paths; record existence, not contents.
- **Background activity.** Check whether apps that don't need it are restricted from background activity/data use (Android battery settings) — reduces silent data collection.
- **Input methods.** Check which keyboard(s) are enabled — third-party keyboards see everything typed; prefer the stock keyboard unless a specific need justifies the risk.

## 4. Audit boundaries — what to check vs never touch

**Safe read-only checks** (any approved collection mode): app inventory, permission grants and usage stats, install source, device-admin/accessibility/notification-listener lists, account list, OS/patch level, encryption state, dev-mode state, listening services and established connections (metadata only — packet contents are never collected).

**Never collect:** app private data (messages, photos, tokens, health records), keystores/credentials, screen contents of sensitive apps (banking, health, messaging), or network traffic interception (VPN/cert changes alter device trust — separate discussion).

**State-changing actions are approval-gated:** uninstall/disable apps, revoke permissions, change settings, disable dev mode. Hand device-UI-only steps to the user.

## 5. Installation and updates

- Install only from official stores or the vendor’s official site.
- Check the developer, download count/reviews (not the only signal), privacy policy and whether the vendor issues updates.
- Keep apps and browser extensions updated.
- Remove extensions you do not use; they can read pages and data.
- Do not install “security”, “cleaner” or “VPN” apps from pop-ups, messages or unknown sites.

## 6. Evidence / next actions

- Anything unexpected: uninstall, run a device scan, and follow the device/incident guidance if it behaved strangely.
- Do not grant broad mailbox, financial or device access just to let an assistant inspect it. Use the narrowest official option.

## Sources

- CISA, Project Upskill Checklist: https://www.cisa.gov/resources-tools/resources/project-upskill-checklist
- CISA, Vet Technologies Before Adding Them to Your Network: https://www.cisa.gov/resources-tools/training/vet-technologies-adding-them-your-network

- Full source list: `../../references/sources.md`
