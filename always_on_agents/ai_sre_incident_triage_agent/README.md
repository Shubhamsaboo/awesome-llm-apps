# 🚨 Always-On AI SRE Incident Triage Agent

A production-style, webhook-driven on-call triage agent built in TypeScript with [FastAgent](https://github.com/fastagent-sh/fastagent) ([fastagent.sh](https://fastagent.sh)). Designed for alert-storm resilience, isolated health probing, and **$0-idle Human-in-the-Loop (HITL) rollback approvals**.

## Key Capabilities

- **Alert-storm safe (`webhook-trigger.ts`):** Invokes `POST /v1/invoke` with `conversation: "incident:<id>"`, `idempotencyKey`, and `whenBusy: "steer"` so duplicate Sentry/PagerDuty/Datadog retries never re-run, while new alert evidence steers an active investigation.
- **Single-turn `codemode` diagnostics:** `codingTools: false` disables shell/filesystem access against untrusted alert payloads, while `codemode: true` lets the agent batch `probe_endpoint` (SSRF-hardened) and `recent_commits` concurrently in one turn.
- **`$0`-idle HITL rollback gate (`rollback_service`):** Calling `rollback_service` pauses execution cleanly via `requiresApproval` (`requiredRole: "oncall-sre"`), persists state to SQLite/PostgreSQL at `$0` idle compute, and resumes once approved by an on-call engineer.
- **Env-configurable LLM providers:** Works with Anthropic, OpenAI, Gemini, DeepSeek, or local Ollama/vLLM via `FASTAGENT_MODEL`.

## Project Structure

```text
ai_sre_incident_triage_agent/
├── fastagent.config.ts              # Tool-only posture + codemode + env model config
├── SYSTEM.md                        # SRE triage instructions
├── skills/incident-runbook/SKILL.md # Structured 4-part triage brief skill
├── src/tools/
│   ├── probe-endpoint.ts            # SSRF-safe HTTPS health probe
│   ├── recent-commits.ts            # GitHub recent commits correlator
│   └── rollback-service.ts          # HITL-gated rollback trigger
├── webhook-trigger.ts               # Sample PagerDuty/Sentry/Datadog forwarder
├── tests/tools.test.mjs             # Deterministic offline unit tests
└── .env.example                     # Safe environment template
```

## Quickstart

Requires **Node >= 22.22** (or Bun >= 1.4.4).

1. **Install dependencies and configure environment:**

```bash
cd always_on_agents/ai_sre_incident_triage_agent
npm install
cp .env.example .env
# Edit .env with your model provider API key (e.g. ANTHROPIC_API_KEY) and FASTAGENT_API_KEY
```

2. **Start the local Agent API server (`:8787`):**

```bash
FASTAGENT_API_KEY=dev-secret FASTAGENT_MODEL=anthropic/claude-sonnet-4-6 npm run dev
```

3. **Simulate an incoming alert webhook (in a second terminal):**

```bash
FASTAGENT_API_KEY=dev-secret node webhook-trigger.ts
```

4. **Review & approve a paused rollback (when `awaiting_approval`):**

```bash
npx fastagent interrupt list
npx fastagent interrupt approve <interrupt-id>
```

## Run Offline Tests

```bash
npm test
```

## Scale-to-Zero Deployment

```bash
npx @fastagent-sh/fastagent deploy init fly
npx @fastagent-sh/fastagent deploy check
```

Built with [FastAgent](https://github.com/fastagent-sh/fastagent) (MIT).
