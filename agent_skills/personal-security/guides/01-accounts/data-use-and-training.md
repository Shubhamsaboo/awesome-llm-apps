# Data use & training — per-account worksheet

> No real identifiers, account data, prompts, or PII in this file. Use generic labels and keep filled-in notes in the private data directory.

This worksheet checks **provider use of your data**, not who can access your account. Access sharing (OAuth apps, public links, shared albums) belongs in [session-and-token-review.md](../02-devices/session-and-token-review.md) and the `data_sharing` check area. Provider training, ads, analytics, and third-party data use belong in the `privacy` check area.

Canonical stop-by-default, essential-processing limitation, and AI-chat minimization rules live in [baseline-controls.md](../../references/baseline-controls.md#data-use-and-training--stop-by-default). This guide adds the per-account questions and evidence shape.

## Check each account

For every asset in the register:

1. **Identify the data** — what the service holds or observes: identity/contact data, messages, files, photos, payments, health data, location, device/usage telemetry, voice/camera, AI prompts, or connector data.
2. **Find the current official control** — open the provider's data-use, privacy, model-training, ads, or AI-history settings. Do not rely on an old policy or article.
3. **Observe the setting** — record whether non-essential use is off/opted out, on, unavailable, or unclear; cite the official page/date.
4. **Check the policy limitation** — if the provider may still use data despite a setting, record that limitation; an off toggle is not proof of no use.
5. **Record the verdict** — `PASS` only when the observed setting disables the non-essential use; `FAIL` when it is enabled or the provider documents non-essential use with no opt-out; `UNKNOWN` when the current state cannot be observed; `NOT_APPLICABLE` only with a reason.
6. **Record the decision** — in the asset note, document keep/disable/switch/avoid/accepted risk, owner, rationale, and review date. An accepted risk does not turn `FAIL` into `PASS`.

## Per-account prompts

| Asset type | What to check | Generic examples of non-essential use |
|---|---|---|
| Email/identity | Account-wide data use, ads, smart/AI features, analytics, model improvement, connected-app data use | Training on mail/assistant content, personalized ads, third-party marketing |
| Finance/banks | Marketing/analytics/affiliate sharing, personalized offers, app telemetry, data sale | Behavioral profiling, affiliate offers, non-service analytics |
| Social/messaging/cloud | Ads/analytics, content/chat history and training, public sharing, AI features, cloud sync/retention, third-party apps | Training on posts/photos/chats, ad targeting, public-link indexing, third-party app resale |
| AI assistants/agents | Model training/improvement, chat history, retention/deletion, connector/MCP data, workspace/admin settings | Training on prompts/files, human review, connector data retention, default history |
| Health | Ads/analytics, training/model improvement, research consent, third-party sharing, AI features, retention/export/delete | Marketing, analytics, research/consent beyond care, data broker sharing, training on health data |
| Government ID | Consent-based sharing, linked apps, marketing/analytics, data retention | Non-essential sharing with partners, marketing profiling |
| Shopping/subscriptions | Personal data collected, model training, personalized ads, marketing/analytics, third-party sharing/data sale, saved data | Ad targeting, data sale, partner marketing |
| Devices/network/home | Telemetry/diagnostics, model training, ads/personalization, assistant/voice history, voice/camera/cloud recordings and retention, router/ISP/cloud-management data, vendor data use, third-party sharing | Usage analytics, ad personalization, voice/recording/assistant review, cloud backup/device data, third-party cloud use |
| Password manager | Telemetry/analytics, AI/training data use, breach-monitoring sharing, provider visibility | Non-essential telemetry, data sharing beyond breach checks |
| Digital property | Registrar/hosting analytics/marketing, WHOIS/privacy, third-party sharing | Marketing profiling, non-essential data sharing |
| Backups/cloud | Model training, analytics, ads, AI features, third-party sharing, retention/deletion, vendor access | Training on backup contents, third-party analytics sharing, vendor access |

## Evidence record

Keep the filled-in check in the asset note and, for deterministic checks, the private ledger:

- Asset ID and generic label.
- Data-use category (training, ads, analytics, third-party sharing, AI history/connectors, or service-only).
- Official page and date observed.
- Observed status: off/opted out, on, unavailable, or unclear.
- Provider limitation or policy caveat, if any.
- Verdict and reason; decision/accepted risk and next review.
- Needs-user action if human login or a policy/tier decision is required.

## Provider-specific notes

Provider menu names and links change. Put provider-specific instructions only in official source notes or citations, not in the generic rule. Do not use provider names as a shortcut for checking every account.

## Related

- [Baseline controls](../../references/baseline-controls.md) — canonical stop-by-default rule and control table.
- [Finding rules](../../references/finding-rules.md) — verdict and evidence discipline.
- [Asset note](../../templates/asset-note.md) — where the per-account record lives.
- [AI assistants & agents](ai-assistants.md) — training, retention, and connector checks.
- [Legal, terms & recourse](../../references/legal-and-recourse.md) — provider terms and data rights.
- [Sources](../../references/sources.md) — official source index.
