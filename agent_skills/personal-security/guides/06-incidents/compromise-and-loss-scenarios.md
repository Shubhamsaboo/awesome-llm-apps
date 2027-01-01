# Compromise and loss scenarios

> Provider-neutral playbook. Use generic labels and asset IDs; never put live email addresses, phone numbers, tokens, or other PII in chat, logs, or this repository. Follow the [security model](../../references/security-model.md) for assets, dependencies, and recovery loops.

Use this guide to think through complete worst cases before an incident and to choose first steps during one. Detailed account-takeover and financial-fraud steps remain in [fraud-account-takeover.md](fraud-account-takeover.md); quick first steps are in [incident-card.md](incident-card.md). Do not change account settings until the action is approved.

## Triage flow

```mermaid
flowchart TD
  Incident["Suspected compromise or loss"] --> Active{"Money moving or active attacker access?"}
  Active -->|Yes| Immediate["Use official app/number now<br/>contain and report"]
  Active -->|No| Root{"Recovery-root, email, phone, device,<br/>or password manager affected?"}
  Root -->|Yes| Cascade["Assume dependent accounts may be affected<br/>check recovery loops and sessions"]
  Root -->|No| Scope["Scope the affected asset and follow its playbook"]
  Immediate --> Clean["Continue from a clean device<br/>revoke sessions/tokens/OAuth/forwarding"]
  Cascade --> Clean
  Scope --> Clean
  Clean --> Verify["Verify recovery, dependent accounts,<br/>and independent break-glass"]
```

## Scenario matrix

| Scenario | Contain first | Check cascade / loop | Recover and verify |
|---|---|---|---|
| **Secondary/recovery email compromise** | Treat all linked accounts as at risk; use the provider’s official recovery flow from a clean device; revoke sessions, tokens, OAuth grants, forwarding/filters, and delegated access; inspect passkeys/authenticators and recovery routes | Check whether this email can reset the primary email or other accounts; check whether the primary email can reset this email (cycle); check shared phone/device/password/browser dependencies | Remove the reverse recovery edge; add or test independent break-glass; verify both emails and dependent accounts; monitor alerts |
| **Primary email compromise** | Use the provider’s official recovery/security flow from a clean device; revoke sessions/tokens/OAuth/app passwords; remove forwarding/filters/delegation; check recovery email/phone/passkeys | Assume accounts that use the primary email for recovery may be targeted; check every recovery-root dependency | Change unique passwords, verify recovery routes, notify critical providers, report fraud where relevant; confirm independent recovery works |
| **Phone/SIM compromise or loss** | Contact the carrier through an official number; lock/port-out protection; revoke sessions on accounts that used SMS or the phone | Check accounts where the phone is a recovery route or second factor; check linked devices and passkeys | Move high-impact accounts away from SMS-only recovery; add authenticator/passkey/security key and independent recovery; verify |
| **Password manager or emergency-kit compromise/loss** | Use the provider’s official recovery process; revoke sessions/devices; move to a clean device; follow the emergency-kit location plan | Assume stored credentials and recovery codes may be exposed; check high-impact accounts and shared vaults | Rotate high-impact passwords, revoke sessions/tokens, review emergency access; test recovery; update the kit location without storing secrets |
| **Device or session-token theft** | Remote lock/wipe if available; sign out sessions; revoke OAuth tokens/app passwords; disconnect unknown remote access; use a clean device | Check accounts with active sessions on the device, saved passwords, passkeys, and recovery codes | Rotate credentials from the clean device; verify recovery; review trusted devices and browser extensions; report theft if needed |
| **Cloud/backup compromise or exposure** | Revoke shared/public links, connected apps, sessions, and tokens; restrict external access; preserve evidence without exposing secrets | Check whether backups contain recovery codes, identity documents, password exports, or other recovery material | Rotate exposed credentials, restore from a clean backup if needed, verify sharing is closed, and re-test restore |
| **Domain/alias/registrar compromise or expiry** | Lock the registrar/account, revoke sessions, review DNS and recovery contacts, renew or recover the domain through the registrar | Check email aliases, sign-in identities, password resets, and services that depend on the domain | Restore DNS and forwarding deliberately, rotate credentials, verify ownership and renewal, and monitor for new aliases |
| **Trusted contact / inactive-account / delegate abuse or unavailability** | Review and revoke delegate/trusted-contact access where possible; confirm provider settings; use an alternate official route | Check whether that person or route is the sole recovery path for important accounts | Add an independent route or trusted contact; verify access conditions and waiting periods; record where the plan is stored |
| **AI agent / connector / token abuse** | Revoke the connector/token/session; disable standing actions; follow provider incident steps | Check scopes, tools, files, calendar, payments, and logs; check accounts the agent could reach | Rotate credentials, least-privilege scopes, re-approve the agent only if needed, and review action history |
| **Shared/family account compromise** | Change access through official account controls; revoke sessions and shared links; notify other authorized users through a separate channel | Check shared recovery routes, family roles, payment methods, and linked devices | Rebuild least-privilege access, separate recovery ownership, and verify each person’s sessions |
| **Lockout / lost factor or provider access loss** | Use the provider’s official recovery process; avoid destructive resets; try an independent break-glass route | Check whether the recovery route depends on the locked account, the same device, or the same phone (loop) | Restore access, add a spare factor and independent recovery, and test recovery before removing the old route |

## Recovery-loop playbook

Use this when two or more assets can reset each other, or when shared dependencies make them fail together. Apply the asset/edge/cycle definitions in the [security model](../../references/security-model.md), then:

1. **Name the assets and labels.** Example: `Email A` (`A-001`) and `Email B` (`A-017`). Use generic labels only.
2. **Map edges and find the loop or shared dependency.** Record capability direction (`B -> A` when `B` can reset `A`) and check shared phone/device/password/browser dependencies.
3. **Contain both sides if either is compromised.** Assume the attacker may have gained the other account or its recovery path.
4. **Break the loop.** Remove one recovery relationship, add an independent recovery route, or make the dependency one-way with equal-or-stronger controls and independent break-glass.
5. **Verify before removing fallbacks.** Test recovery, revoke sessions/tokens, re-check recovery settings, and record the tested date.
6. **Document residual risk.** If a loop cannot be removed, record the accepted risk, compensating controls, and what would trigger a re-review.

## What not to do

- Do not assume one password change fixes a multi-account compromise; check sessions, tokens, OAuth grants, forwarding, recovery routes, and passkeys too.
- Do not use a provider contact or link from the suspicious message.
- Do not make recovery changes that could lock you out before testing an independent path and getting approval.
- Do not create a new asset row for a scenario or a loop; add a new row only for a separate asset.
- Do not repeat real identifiers in chat or public notes; use asset IDs and generic labels.

## Related

- [Security model](../../references/security-model.md) — architecture and recovery-loop diagrams.
- [Identity & recovery graph](../01-accounts/identity-recovery-graph.md) — dependency worksheet.
- [Fraud & account takeover](fraud-account-takeover.md) — detailed takeover and financial-fraud steps.
- [Incident card](incident-card.md) — first 10 minutes.
- [Evidence collection](../../references/evidence-collection.md) — redaction and chat/output rules.
