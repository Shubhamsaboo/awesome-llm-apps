# Host notes and capability fallbacks

Use these rules when the agent's tools do not cover the audit path. Detect capabilities before collecting; do not assume a browser or computer-use tool works.

## Access selection

Use [access-and-automation.md](access-and-automation.md) for the provider automation preflight, preference order, fallback rules, and user-burden rule. This file covers host capability detection, known limits, and capture fallbacks only. Apply [finding-rules.md](finding-rules.md#exhaust-before-declaring-unknown) for `UNKNOWN` exhaustion, `CAPABILITY_GAP`, `attempted_modes`/`blocked_by`, and needs-user queueing.

## Known limits to detect

- **Mail connectors are not account security pages.** Mail metadata or settings can cover mail forwarding, filters, and connected apps, but do not prove the email provider account's 2FA, passkeys, active sessions, or all OAuth grants. Report uncovered account checks as `UNKNOWN`.
- **Browser automation may fail provider login or provider blocks.** Run the provider automation preflight in [access-and-automation.md](access-and-automation.md) first. Some providers block automated browsers, rate-limit sessions, or have passkey/device checks. Follow [access-and-automation.md](access-and-automation.md) and [evidence-collection.md](evidence-collection.md#local-browser-session) for human-only steps and fallbacks; do not switch to requesting credentials or cookies.
- **Desktop computer-use may fail on Wayland/GNOME.** If the tool cannot target a window or denies input on the session, use manual steps or a redacted packet instead of improvising.
- **A blocked automation path is a capability limit, not a reason to bypass controls.** Fall back to guided manual checks or a redacted packet and record `blocked_by` (`automation_restricted` or `account_lock_risk` where applicable).
- **Screen capture can expose unrelated tabs and PII.** Use a dedicated profile/window or VM. If the tool can only capture the whole screen, stop and ask the user to isolate the window; otherwise use manual/redacted evidence.
- **Signed-in browser and screen tools are privileged.** Follow the read-only collection and hard-boundary rules in [evidence-collection.md](evidence-collection.md#read-only-collection) and [access-and-automation.md](access-and-automation.md#hard-boundaries).

## Device shell capability

- For device-resident checks, detect whether a local shell path exists: terminal on the audited computer, ADB/authorized device for phones, vendor console where offered.
- ADB or equivalent requires the user to enable developer/USB debugging; treat that enablement itself as a finding and plan revocation after the audit. If the user cannot or will not enable it, fall back to guided manual per [phone-and-computer.md](../guides/02-devices/phone-and-computer.md) — do not assume technical ability.
- Record which path was used (`terminal`, `adb`, `manual`, `deferred`) in the finding review.

## Browser capability check

- Apply the provider automation preflight in [access-and-automation.md](access-and-automation.md) before using browser automation.
- Confirm the browser tool can navigate and read the visible official page.
- Confirm the user can isolate the session (dedicated profile/window/VM) or close unrelated tabs.
- Follow browser guardrails, official-domain/URL, no-download/script, and screenshot rules in [evidence-collection.md](evidence-collection.md#local-browser-session); use capture fallback below only when screen capture is unavoidable.

## Capture fallback

When a screen read is unavoidable:

- Prefer a target-window or region capture, never a full-screen capture.
- Ask the user to close unrelated tabs/windows and hide notifications.
- Extract only generic labels, counts, booleans, dates, and official page references.
- Redact account emails, phone numbers, family names, hostnames, IPs, and any visible secrets before storing or sharing.
- Delete the raw capture after extracting the evidence reference when it is no longer needed.

## Approval and stop conditions

Follow the canonical stop conditions in [evidence-collection.md](evidence-collection.md#stop-conditions), approved-remediation and verification rules in [evidence-collection.md](evidence-collection.md#approved-remediation), and hard boundaries in [access-and-automation.md](access-and-automation.md#hard-boundaries). In full-register mode, queue human-only blockers in the needs-user list and continue other safe read-only assets when possible.
