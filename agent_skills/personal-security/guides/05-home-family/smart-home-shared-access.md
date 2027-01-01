# Smart home & shared family access

> No passwords or OTPs in this file. Use generic device/account labels.

## 1. Smart-home inventory

| Device | Vendor/app | Account used | Default password changed? | Firmware | Network (main/guest/IoT) | Data/remote access | Keep / isolate |
|---|---|---|---|---|---|---|---|
|  |  |  |  |  |  |  |  |

Include cameras, doorbells, locks, plugs, lights, thermostats, speakers, hubs, printers and appliances.

## 2. Vet before adding a device

- Who is the manufacturer/vendor? Do they have a track record for security/privacy updates?
- Does the device support a unique password, MFA where available, encryption and current firmware?
- Check what data it collects and how it is shared/used with [data use & training](../01-accounts/data-use-and-training.md).
- Can you turn off features you do not need (remote access, microphone, location, cloud sharing)?
- Is the vendor still supporting the product? What happens when support ends?
- Check whether the device/app can work without unnecessary cloud access.

## 3. Secure the devices

- Change default passwords immediately. Use unique passwords; do not reuse the Wi-Fi password.
- Put IoT/smart-home devices on a guest/IoT network with client isolation if supported. Keep phones/laptops on the main network.
- Update firmware/apps. Replace devices that no longer receive security updates.
- Review app permissions and cloud sharing. Turn off remote access/microphone/location if not needed.
- Use strong account security (passkey/2FA) for the vendor account that controls the device.
- For cameras/doorbells: secure the physical device, use privacy settings, and limit who can view streams. See [home-cameras.md](../02-devices/home-cameras.md) for the camera/privacy audit and [physical-security.md](physical-security.md) for entry points and habits.
- Disable unused features/remote access. Do not expose device admin interfaces to the internet.
- Where the vendor allows, prefer generic/pseudonymous account details over your real identity for device accounts.
- Check physical mic/camera switches or scheduling on voice assistants and cameras; disable hardware listening where supported.
- Check which safety-critical devices (alarms, locks) depend on cloud control vs work locally — know the failure mode for each.

## 4. Shared family access

- Use separate accounts/profiles where possible. Avoid shared passwords.
- For a family member who needs access, use the official family/guest/additional-user feature or a password-manager shared vault.
- Children: use child accounts/supervised access where available; review apps, purchases, location and camera/device permissions.
- Older relatives: simplify the setup, keep emergency contacts, and use official features for remote help. Do not hand over your main accounts casually.
- Review shared access periodically; remove people/devices that no longer need it.

## 5. Emergency & inactive-account access

- Keep a recovery kit: official contacts, account recovery options, trusted contacts, and where recovery codes are kept. Do not put the codes in this file.
- Consider account-recovery contacts and inactive-account tools offered by your email/social/cloud providers; use their official help pages.
- Choose what a trusted person can access, for how long, and under what conditions. Store the instructions privately.
- Review after a move, phone change, relationship change, or once a year.

## Sources

- CISA, Securing the Internet of Things (IoT): https://www.cisa.gov/news-events/news/securing-internet-things-iot
- CISA, Vet Technologies Before Adding Them to Your Network: https://www.cisa.gov/resources-tools/training/vet-technologies-adding-them-your-network

- Full source list: `../../references/sources.md`
