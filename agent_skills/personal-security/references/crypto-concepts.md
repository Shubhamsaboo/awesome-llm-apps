# Crypto concepts for normal people

> Plain-language grounding for audit conversations. This is education, not a checklist — use it to explain *why* a control matters, not to verify implementations (you cannot audit cryptography yourself; you verify that reputable tools and settings are in use).

## The five ideas that explain most of it

**1. Encryption protects content, not metadata.**
End-to-end encryption hides *what* you say. It does not hide *who* you talk to, *when*, *how often*, or *from where*. Apps and providers still collect metadata. "Encrypted" never means "anonymous".

**2. Full-disk encryption protects the device when it is OFF or LOCKED.**
FDE (BitLocker/FileVault/LUKS) encrypts everything at rest. It does nothing while the device is running and unlocked — malware or a shoulder-surfer on an unlocked machine bypasses it entirely. This is why auto-login/unattended-unlock defeats FDE, and why "shut down, don't sleep" matters for physical security.

**3. The key is the secret — everything else is just locking.**
Encryption is only as strong as key custody. If your password manager's "forgot password" can rebuild your vault, the vendor holds a key that can decrypt it — that is not zero-knowledge. Same for backups: an encrypted backup whose key sits on the same device or in the same cloud account protects against theft of one, not both. *The recovery path is the security boundary.*

**4. E2EE is a property of a conversation, not an app.**
"This app has encryption" is meaningless until you know *which* messages are covered. Common gap: messages are E2EE in transit but cloud backups are stored unencrypted — your "encrypted" chat history sits readable in a backup. Always ask: encrypted where, against whom, including backups?

**5. Algorithms age; protocols and practices matter more.**
You do not need to choose AES vs ChaCha20 — reputable tools already did. What ages is *where keys live* and *who holds them*. Post-quantum cryptography is rolling out automatically in browsers and major services (NIST finalized standards in 2024); for consumers the correct action is "keep software updated," not configuring anything.

## How this maps to audit checks

| Concept | Where it shows up in checks |
|---|---|
| Metadata vs content | messaging/cloud guide — set expectations, don't over-claim |
| FDE scope | device guide — verify FDE on, auto-login off, recovery key stored separately |
| Key custody | password-manager + backups guides — recovery flow test, key stored offline |
| E2EE scope | messaging guide — check backup encryption specifically |
| Algorithm age | supply-chain guide — keep tools updated, prefer maintained/reputable providers |

## What you cannot verify (and should not pretend to)

- Whether a vendor's implementation is actually zero-knowledge — you verify their *claims* (security docs, audits, recovery flow behavior), not the math.
- Whether TLS/certificates are correctly configured on a site — the browser does this; your check is "never bypass warnings, keep browser updated."
- Whether an app's "encrypted" marketing claim covers backups, linked devices or metadata — read the specific setting, not the landing page.

## Sources

- NIST post-quantum standards transition: https://www.nist.gov/pqc
- EFF Surveillance Self-Defense: https://ssd.eff.org/
- Signal/WhatsApp security documentation (E2EE scope and backup caveats)

- Full source list: `sources.md`
