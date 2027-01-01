# Transport security — TLS, DNS & VPN

> Transport security is what protects data while it moves. HTTPS encrypts content but not metadata (which sites you visit is still visible to your network/ISP). These checks apply to browsers, apps and home networking.

## 1. Browser transport

- Enable "always use secure connections" / HTTPS-Only mode in each browser (Chrome: Settings > Privacy and security > Security; Firefox: Settings > Privacy & Security > HTTPS-Only Mode).
- Never click through certificate warnings. A warning means the connection may be intercepted; proceed only after understanding why it appears. Habitual click-through defeats the protection.
- Do not enter passwords or personal data on `http://` pages; check the padlock before submitting forms.
- Keep browsers updated — they ship new TLS/transport protections automatically, including post-quantum hybrid key exchange where supported. Nothing extra to configure for PQC today.

## 2. DNS — who resolves your lookups

Plain DNS (port 53) is unencrypted: your ISP or network can see every domain you look up and could redirect or inject answers (DNS hijacking).

- Check what DNS your router hands out (router admin > DHCP/LAN settings) and what your devices actually use (a DNS leak test site shows the real resolvers).
- Prefer a reputable resolver: your ISP's default is acceptable; privacy-focused options include Cloudflare (1.1.1.1), Quad9 (9.9.9.9) or NextDNS. Encrypted DNS (DoH/DoT) hides queries from the ISP but moves trust to the resolver — pick one whose logging policy you accept.
- Enable "secure DNS" in the browser if the router-level setup is not changed; verify with a leak test that queries actually go encrypted and do not leak to the ISP.
- Avoid unknown "free DNS" services; they may log or sell query data.
- If you own a domain, DNSSEC/registrar controls are covered in [digital-property.md](../01-accounts/digital-property.md).

## 3. IPv6 on the home network

IPv6 gives devices public addresses — there is no NAT hiding them the way IPv4 does. Protection depends entirely on the router firewall.

- Check the router for an IPv6 firewall/filter setting and ensure it is enabled; disable any "IPv6 without firewall" / IPv6 DMZ / passthrough mode.
- If the router has no IPv6 firewall control and you do not need IPv6, consider disabling IPv6 on the router or per-device.
- Re-check after router/firmware changes; some routers reset IPv6 settings on update.

## 4. VPN — when it helps and when it is theater

A VPN moves trust from your ISP to the VPN provider; it does not create anonymity and does not stop phishing, malware or website tracking.

- Useful for: untrusted networks (public Wi-Fi), censorship/geo-restrictions, or remote access you control.
- Not useful for: hiding from the websites you visit, stopping trackers, or general "security".
- If you use one: choose a provider with an independent security audit and a clear no-log policy; avoid free VPNs (they commonly log and resell data); enable the kill switch and DNS-leak protection; verify the tunnel is actually up before sensitive work.
- On your own home network with HTTPS everywhere, a VPN adds little for a normal user.

## 5. ISP-managed routers — the TR-069 reality

Many ISP-provided routers keep TR-069/CWMP (ISP remote management) enabled. Your admin password does not control it — the ISP can reach the router regardless. Port 7547 is among the most-exposed services on the internet.

- Check router settings for "Remote Management", "Remote Admin", "CWMP" or "TR-069"; disable what you can.
- Accept the residual: on ISP hardware you cannot fully remove ISP access. If that matters, use your own router (see router-and-wifi.md §4) or replace end-of-life ISP gear.

## 6. Related

- [router-and-wifi.md](router-and-wifi.md) — router hardening, Wi-Fi encryption, NAT/forwarding.
- [connected-devices.md](connected-devices.md) — reviewing devices on the network.
- [phone-and-computer.md](../02-devices/phone-and-computer.md) §4 — endpoint inbound/outbound exposure.

## Sources

- CISA, Home Network Security: https://www.cisa.gov/news-events/news/home-network-security
- EFF, Surveillance Self-Defense: https://ssd.eff.org/
- Internet Society, Encrypted DNS factsheet: https://www.internetsociety.org/resources/doc/2024/what-is-encrypted-dns/

- Full source list: `../../references/sources.md`
