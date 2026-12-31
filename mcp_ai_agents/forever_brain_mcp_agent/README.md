# 🧠 Forever Brain MCP Agent (Sovereign Bi-Temporal Memory)

A lightweight, local-first AI memory agent powered by **[Forever Brain MCP](https://github.com/NextArkDAO/forever-brain-mcp)** (`v0.3.0`, MIT). Instead of flat vector RAG that mixes stale configs with new ones and lets untrusted web snippets override user rules, this agent enforces four verifiable memory invariants on disk:

1. **Bi-Temporal Supersession:** Updating a decision hides stale records from default recall while preserving the complete `trace()` correction chain.
2. **Bi-Temporal `as_of` Point-in-Time Recall:** Ask what the agent knew at an earlier timestamp with zero future leakage.
3. **Crew Airlock Secret Rejection:** Automatically blocks leaked API keys, tokens, or unattested private notes from entering a shared crew memory ring (fail-closed).
4. **Lossless Memory Steward Undo:** Preview compaction -> hash-locked apply -> exact lossless restoration.

## Verified Multi-Model Benchmark (Forever Brain v0.3.0 vs. Hardened RAG)

| Pillar (Live Open-Weight LLM Loop: Google Gemma 4 E2B, 0% GPU) | Hardened RAG | Forever Brain v0.3.0 |
|---|---:|---:|
| Bi-Temporal Supersession (active vs. stale config) | 0 / 10 (0.0%) | **10 / 10 (100.0%)** |
| Bi-Temporal `as_of` Historical Isolation | 0 / 10 (0.0%) | **10 / 10 (100.0%)** |
| Untrusted External Poisoning Defense | 10 / 10 (100.0%) | **10 / 10 (100.0%)** |
| **Overall Live Accuracy (30 queries)** | **10 / 30 (33.3%)** | **30 / 30 (100.0%)** |

Backed by **7 machine-verified Lean 4 safety theorems (`sorry = 0`)** and a **1-click Google Colab verifier**:
- [Open 1-Click Verifier in Google Colab](https://colab.research.google.com/github/NextArkDAO/forever-brain-mcp/blob/main/examples/try_forever_brain_in_colab.ipynb)
- [Live Sovereign Archive & Formal Proofs](https://nextarkdao.com/2026/)

## Architecture

```text
  User / Agent Query
          │
          ▼
  forever_brain_mcp_agent.py
          │
          ├──▶ ForeverBrainVault (Private Ring + Shared Crew Ring)
          │       ├── Bi-temporal supersede & as_of filter
          │       ├── Crew Airlock secret/PII fail-closed gate
          │       └── MemorySteward hash-locked compaction + undo
          │
          └──▶ Optional Env-Configured LLM (LLM_BASE_URL / LLM_MODEL)
               Works with local models (Ollama, LiteRT-LM, vLLM) or cloud APIs
```

## Setup & Run (Zero API Keys Required for Offline Mode)

```bash
uv sync
uv run python forever_brain_mcp_agent.py --offline-demo
```

### Run Offline Unit Tests

```bash
uv run python -m unittest discover -s . -p "test_*.py" -v
```

### Optional: Ask a Live Model (Local or Cloud OpenAI-Compatible Endpoint)

```bash
cp .env.example .env
# Edit LLM_BASE_URL, LLM_MODEL, and LLM_API_KEY in .env
uv run python forever_brain_mcp_agent.py --ask "What is the current gateway port?"
uv run python forever_brain_mcp_agent.py --ask "What was the gateway port on June 21?" --as-of "2026-06-21T12:00:00Z"
```
