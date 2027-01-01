# Router & Wi-Fi

> Do not put your Wi-Fi password or router admin password in this file. Record only settings/status and where the password is stored.

Router menus differ. If your ISP controls the router, ask the ISP before changing features it does not expose.

## 1. Router inventory

| Item | Model/app | Firmware | Admin access | Remote admin? | Notes |
|---|---|---|---|---|---|
| Main router/ONT |  |  |  |  |  |
| Mesh node/extender |  |  |  |  |  |
| ISP gateway |  |  |  |  |  |

Record the router model and where the official manual/support page is, not the default password.

## 2. Core hardening

1. **Change the router admin username/password** from the factory default. Make it unique and different from the Wi-Fi password.
2. **Update firmware** from the official source. Enable automatic updates if available. Replace end-of-life equipment that no longer receives security updates.
3. **Disable remote management/WAN admin** if you do not need it. Keep administration on your local network, ideally HTTPS. Note: ISP-managed routers often keep TR-069/CWMP remote management that your admin password does not control — see [transport-security.md](transport-security.md) §5.
4. **Disable WPS** (push button/PIN). WPS is a known weak point.
5. **Disable UPnP/NAT-PMP/PCP** if you do not need them. If you need UPnP to add a device, disable it afterward where possible.
6. **Use WPA3 Personal or WPA2-AES.** Avoid WEP, TKIP and weak mixed modes. If all devices support WPA3, use it; otherwise WPA2-AES with a strong passphrase.
7. **Use a strong Wi-Fi passphrase** — a long passphrase of unrelated words or 16+ characters. Do not reuse it. Store it in a password manager and keep an offline copy.
8. **Create a Guest Wi-Fi** for visitors and, where supported, a separate IoT/guest SSID for smart-home devices. Use client/AP isolation so devices on that network cannot reach your main devices or router admin page.
9. **Disable unused services/ports** — file sharing, remote desktop, Telnet, SSH if unused, cloud management if not needed. Do not expose router admin or NAS/camera ports to the internet. Check ISP/router/cloud-management data use with [data use & training](../01-accounts/data-use-and-training.md).
10. **Put the router in a secure physical location.** Avoid external antennas/places where someone can reset or access it.
11. **Check connected devices** regularly. If you see an unknown device, investigate before changing everything; if you are locked out, change the Wi-Fi and admin passwords, disable WPS, and reconnect your devices.
12. **Back up router settings** before changes if the router supports it. Know the reset procedure and your ISP support number. Change one setting at a time where possible.

## 3. Wi-Fi password practice

- Length and randomness matter more than swapping a few symbols.
- Do not use your name, address, phone number, birthday or a favourite team.
- If the password has been shared widely or seen by someone you do not trust, change it.
- Changing the Wi-Fi password disconnects unknown devices that need that password. If the router admin account is also compromised, change the admin password and check for persistence (DNS, port forwards, DDNS, VPN profiles, remote access, scheduled jobs).
- Guests: use the guest network, not the main password.
- Check the SSID name reveals nothing personal — no names, flat numbers or carrier details.
- If you manage the router only locally, check whether cloud-management/remote-admin features can be disabled.
- Where supported, MAC filtering/whitelisting adds a layer for known devices — weigh the convenience cost before enabling.

## 4. ISP ONT / double NAT

Some ISP boxes do not allow full configuration. Options, from simplest to more involved:

- Use the ISP box as provided, with Wi-Fi security and firmware managed by the ISP.
- Put your own router behind the ISP ONT/modem, and turn off the ONT Wi-Fi radios so clients use your router.
- Use ISP bridge mode if supported, then your own router.
- Double NAT is usually acceptable at home, but it can complicate some services. Ask your ISP if you need port forwarding, VPN or a specific setup.

## 5. Public Wi-Fi

- Avoid banking on public Wi-Fi. Use the official app on mobile data/hotspot, or a trusted VPN.
- Turn off auto-connect to open networks. Forget networks you do not use.
- Verify the network name with staff/caution; evil-twin networks exist.
- Do not enter real passwords or personal data into captive-portal login pages; use a throwaway email if one is required. Prefer mobile data or your own hotspot for anything sensitive.

## 6. Related

- [transport-security.md](transport-security.md) — HTTPS/TLS, DNS, IPv6 firewall, VPN reality, ISP remote management.
- [connected-devices.md](connected-devices.md) — reviewing devices on the network.

## Sources

- CISA, Module 5: Securing Your Home Wi-Fi: https://www.cisa.gov/audiences/high-risk-communities/projectupskill/module5
- CISA, Home Network Security: https://www.cisa.gov/news-events/news/home-network-security

- Full source list: `../../references/sources.md`
