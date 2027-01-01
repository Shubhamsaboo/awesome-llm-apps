# Security model

This reference explains how the skill models assets, recovery dependencies, scenarios, and playbooks. It is provider-neutral: use generic labels such as `Email A`, `Email B`, and `Bank A`; do not put live email addresses, phone numbers, or other identifiers in public files, prompts, logs, or chat.

## Core model

- **Asset** — one separate sign-in identity, device class, recovery root, or meaningful account. A separate email account with its own sign-in/recovery is its own asset row, even when it is used as recovery for another email.
- **Dependency edge** — a recovery route or shared dependency. Direction matters: if `Email B` can reset `Email A`, write `Email B -> Email A` ("can reset").
- **Recovery cycle** — `A -> B -> A`; each account can reset the other. A cycle is a property of the dependency graph, not a new asset.
- **Scenario** — a question applied to an asset and its edges: compromise, loss, lockout, cascade, or recovery loop. Record scenario outcomes in the asset note/review; do not create an asset row just for a scenario.
- **Playbook** — ordered response: contain, deny cascade, recover via an independent path, verify, monitor, and record.
- **Private data** — live notes and evidence stay in the private data directory; public docs, templates, logs, and chat use generic labels only. If a real identifier must be mapped to a label, keep the single map in the optional private `~/.personal-security/notes/session-notes.md`; route sensitive detail through private reports/reviews and share only path plus section in chat.

## Recovery loop anti-pattern

```mermaid
flowchart LR
  A["Email A (A-001)<br/>primary email"]
  B["Email B (A-017)<br/>secondary email<br/>separate asset"]
  P["Shared phone / device /<br/>password / browser profile"]

  B -->|"can reset"| A
  A -->|"can reset"| B
  P -.-> A
  P -.-> B

  classDef risk fill:#fee2e2,stroke:#b91c1c,color:#111;
  class A,B,P risk;
```

A cycle normally exists when `Email A` uses `Email B` as a recovery route and `Email B` uses `Email A` as a recovery route. The same shared phone, device, password, or browser profile can also make compromise or loss correlated even when the two accounts are not each other’s recovery route.

## Cascade and blast radius

```mermaid
flowchart TD
  B["Email B compromised"] -->|"controls recovery mailbox"| A["Email A compromised"]
  A --> Bank["Bank A"]
  A --> Social["Social accounts"]
  A --> Cloud["Cloud storage"]
  A --> PM["Password manager recovery"]
  A --> Other["Every account that uses Email A as recovery"]
```

## Target architecture

```mermaid
flowchart TB
  BG["Independent break-glass<br/>offline codes / hardware key /<br/>trusted contact; not Email A, Email B,<br/>same phone, or same device"]
  A["Email A (A-001)<br/>primary email"]
  B["Email B (A-017)<br/>secondary email"]
  AR["A independent recovery / break-glass"]
  BR["B independent recovery<br/>not Email A"]
  Shared["No shared phone, device, password, or browser profile"]

  BG --> A
  BG --> B
  B -->|"can reset (one-way only)"| A
  A --> AR
  B --> BR
  Shared -.-> A
  Shared -.-> B

  classDef safe fill:#dcfce7,stroke:#166534,color:#111;
  class BG,AR,BR,Shared safe;
```

Rules for the target state:

- No `A -> B -> A` recovery cycle.
- Do not share a phone, device, password, browser profile, or passkey ecosystem where compromise of one would expose the other.
- If one account can reset another, it must have equal-or-stronger controls.
- Both accounts need an independent break-glass route that does not depend on either email or the same phone/device.
- If you remove the recovery relationship completely, record that both accounts recover independently.

## Skill and data architecture

```mermaid
flowchart TB
  subgraph Public["Public repo: provider-neutral rules and templates"]
    Assets["1. Asset model<br/>Email A (A-001), Email B (A-017), Bank A ...<br/>one row per separate sign-in identity/device class"]
    Graph["2. Dependency graph<br/>recovery routes, cycles/loops,<br/>shared phone/device, single points of failure"]
    Scenarios["3. Scenario layer<br/>compromise, loss/lockout, cascade, recovery loop"]
    Playbooks["4. Playbooks and controls<br/>contain -> break glass -> verify -> review"]
    Boundary["5. Output boundary<br/>generic labels only; no PII in chat/logs/repo"]
    Assets --> Graph --> Scenarios --> Playbooks --> Boundary
  end

  subgraph Private["Private data outside repo"]
    Notes["asset-register.md, needs-user.md, check-results.jsonl<br/>assets/A-001.md, A-017.md<br/>notes/session-notes.md (optional map)<br/>reviews/, reports/, evidence/"]
  end

  Templates["Public templates"] -.-> Notes
  Notes -.->|"redacted observations"| Scenarios
```

Scenario formula:

```text
SCENARIO = ASSET x DEPENDENCY GRAPH x PLAYBOOK
```

Example:

- **Asset:** `Email B` (`A-017`)
- **Edge:** `Email B` can reset `Email A` (`A-001`)
- **Scenario:** `Email B` compromised
- **Playbook:** contain `Email B`, verify `Email A`, use independent break-glass, revoke sessions/tokens, re-check recovery routes

## Applying the model

1. Add a separate asset row for each separate sign-in identity, device class, or meaningful account. For example, a secondary email is its own row, not a note hidden under the primary email.
2. Map recovery routes as directed edges and mark shared phone/device/password dependencies.
3. Find cycles, fan-out, and single points of failure in the dependency graph.
4. Complete the worst-case scenarios for every high-impact or recovery-root asset and record residual risk in the asset note.
5. Use the scenario playbook to contain, recover, and verify; do not treat a scenario as a new asset.
6. Keep live identifiers in private data only; use generic labels in public docs and chat.

## Related

- [Identity & recovery graph](../guides/01-accounts/identity-recovery-graph.md) — recovery dependency worksheet and loop checks.
- [Compromise and loss scenarios](../guides/06-incidents/compromise-and-loss-scenarios.md) — scenario playbook.
- [Evidence collection](evidence-collection.md) — chat/output privacy and redaction rules.
- [Account classification](account-classification-and-prioritization.md) — priority and critical dependencies.
