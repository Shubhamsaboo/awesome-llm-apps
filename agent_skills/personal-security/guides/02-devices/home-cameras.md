# Home cameras

> No passwords, network details, serial numbers or layout plans in this file. Use generic labels; keep photos/inventory detail in the private data directory.

Cameras deter and document; for break-in prevention see [physical-security.md](../05-home-family/physical-security.md). This guide covers the digital side: configuration, accounts, privacy and remote access.

## 1. Camera/doorbell inventory

| Device | Location | Recording (cloud/local) | Vendor account 2FA | Firmware current | Shared viewers | Notes |
|---|---|---|---|---|---|---|
|  |  |  |  |  |  |  |

## 2. Camera hardening (digital side)

- **Default passwords** — change on every camera/doorbell/NVR; they are publicly listed and scanned automatically. Unique per device, stored in the password manager.
- **Firmware** — enable auto-update where offered; otherwise check quarterly. End-of-life cameras that stop receiving updates should be replaced or isolated.
- **Remote access/ports** — prefer the vendor's official app/cloud path; do not enable direct port forwarding, UPnP mappings or exposed streaming (RTSP) ports to the internet. Disable remote access entirely if you only view when home.
- **Third-party access** — disable ONVIF/integration features you do not use; review shared users and remove anyone who no longer needs access.
- **Vendor account** — the account controlling cameras needs the strongest 2FA available; it is a single point of failure for every camera.

## 3. Camera privacy

- **Who can view** — review shared users/family access; understand that cloud-stored footage is accessible to the vendor and, depending on jurisdiction/vendor policy, can be shared with law enforcement. Some camera vendors run law-enforcement sharing programs — check yours.
- **Local vs cloud** — local recording (NVR/SD card) keeps footage on your property, works offline, no subscription, but is lost if the recorder is stolen/destroyed. Cloud survives device theft but means vendor access and monthly cost. Choose per camera; a hybrid (local + cloud for events) is common.
- **Privacy zones/masks** — block neighbors' windows/property and public areas the camera can see; test the live view to confirm.
- **Recording schedule** — motion-only vs continuous; consider schedules or disabling indoor cameras during occupied hours.
- **Audio/microphone** — disable if two-way audio is not needed; recording conversations carries extra legal/privacy weight.
- **Placement** — no cameras in bedrooms/bathrooms; nothing pointed at neighbors' private spaces. Walk your property from the neighbor's perspective.

## 4. Hijacking reality

Automated attacks scan for default passwords and unpatched firmware — mostly for use in botnets, not targeted spying. Credential stuffing (reused passwords) is the realistic vector against you personally. Changing defaults + unique passwords + 2FA removes the overwhelming majority of risk. Do not panic over rare targeted cases; do the basics consistently.

## 5. Related

- [physical-security.md](../05-home-family/physical-security.md) — locks, entry points, inventory, away mode, public-place habits.
- [smart-home-shared-access.md](../05-home-family/smart-home-shared-access.md) — IoT device vetting, vendor accounts, network isolation.
- [connected-devices.md](../03-network/connected-devices.md) — reviewing devices on the network.
- [transport-security.md](../03-network/transport-security.md) — remote access/port exposure context.

## Sources

- CISA, Securing the Internet of Things: https://www.cisa.gov/news-events/news/securing-internet-things-iot
- EFF, Street-Level Surveillance / police access guidance: https://www.eff.org/issues/street-level-surveillance
- Full source list: `../../references/sources.md`
