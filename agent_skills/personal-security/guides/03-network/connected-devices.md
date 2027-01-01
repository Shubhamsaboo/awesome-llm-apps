# Connected devices & unknown devices

> Do not put Wi-Fi/router passwords or full MAC addresses in this file. Use last-4 or a local reference in the private data directory.

## 1. Find all devices & inventory

Find every device you own or that can use your network. Use the router DHCP/client
list, OS device settings/account device lists, Bluetooth/paired devices, vendor
apps, and a physical walkthrough. Record what you saw, reconcile duplicates, and
treat unmatched devices as unknown.

This file is the current inventory. For a dated check, keep a snapshot of the observed rows and raw exports/proof in the private data directory outside the repo.
Do not create a new asset row per device by default: `A-003`, `A-004` and `A-007`
are class-level records. Use `device_ref` in a check row only if a per-device
check is actually needed.

Inventory rules:

- One row per discovered device; use a generic label/owner/type, not account numbers.
- Use MAC last-4 or a local reference; full identifiers stay in private data-directory notes.
- Unknown/unmatched devices: status `UNKNOWN` and reconcile into the A-009 work queue.
- Update this file when devices change; do not treat a dated snapshot as the permanent inventory.

| Device | Owner/use | Type | Network/SSID | MAC last4 | Firmware | Default password changed? | Purpose | Keep / isolate |
|---|---|---|---|---|---|---|---|---|
|  |  |  |  |  |  |  |  |  |

Include phones, laptops, tablets, printers, TVs, cameras, doorbells, smart plugs, hubs, speakers, mesh nodes and ISP equipment.

## 2. Unknown device process

1. Check the router’s connected-device list. Note the device name/type and whether it matches something you own.
2. If you cannot identify it, treat it as unknown. Do not assume it is safe because it has a normal name.
3. Check whether your router supports blocking/isolating a device. If yes, block it and investigate from a safe device.
4. If you suspect an unauthorized device: change the Wi-Fi password and router admin password, disable WPS, and reconnect your known devices. This is disruptive; plan for it.
5. If the router admin account may have been compromised, also check DNS settings, port forwards, DDNS, VPN profiles, remote access, scheduled jobs and firmware. A Wi-Fi password change alone may not be enough.
6. Update firmware on the router and affected devices. Replace end-of-life devices that cannot be secured.

## 3. IoT / smart-home devices

- Change default passwords immediately. Use unique passwords; do not reuse the Wi-Fi password.
- Put IoT devices on a guest/IoT network with client isolation if the router supports it.
- Keep IoT firmware updated. Replace devices that no longer receive updates.
- Review cloud/app access: who can see camera/phone data, what is shared, and whether remote access is needed.
- Check vendor data use and retention with [data use & training](../01-accounts/data-use-and-training.md).
- Be careful with cameras/doorbells: use strong locks, encryption if available, and a secure physical location.

## 4. Mesh / extenders

- Update all nodes, not just the main router.
- Use unique admin passwords for each device/system where possible.
- Disable cloud/remote management if you do not need it.
- Check that nodes use the same security settings and firmware.

## 5. Evidence

| Date | Device/name | What I saw | Action | Result |
|---|---|---|---|---|
|  |  |  |  |  |

## Sources

- CISA, Module 5: Securing Your Home Wi-Fi: https://www.cisa.gov/audiences/high-risk-communities/projectupskill/module5
- CISA, Home Network Security: https://www.cisa.gov/news-events/news/home-network-security

- Full source list: `../../references/sources.md`
