# 🧭 Grounded Semantic API Router

Route plain-English requests to schema-validated REST endpoints using **max-pool vector retrieval**, **deterministic schema rules first**, optional **LLM extraction**, and a **strict literal grounding gate** that rejects hallucinated parameters before calling an API.

Runs **100% offline with zero API keys** by default (local feature-hashing embeddings + rules), and optionally connects to **Ollama** or **OpenAI**.

## Why This Pattern?

When mapping natural language to API calls, pure-LLM tool calling often invents missing IDs, amounts, or enum values. This tutorial demonstrates a reliable two-stage pipeline:

```text
"Refund $25 on order 8820 because it arrived broken"
   │
   ├─ Stage 1 · Recall   embed request → max-pool cosine similarity over endpoint examples
   │                     → POST /api/v1/orders/{order_id}/refund
   │
   ├─ Stage 2 · Rules    extract order_id=8820, amount=25.0, reason="it arrived broken"
   │                     (0 LLM calls when rules cover all fields)
   │
   └─ Stage 3 · Ground   optional LLM fills remaining gaps; grounding gate rejects any
                         value not literally verified in the original request
```

## Features

- **Max-pool endpoint routing:** Scores each API endpoint by its best-matching example utterance rather than averaging unrelated examples, with automatic abstention below confidence threshold.
- **Deterministic extraction first:** Extracts emails, ISO dates, enums, currency values, and contextual IDs (`order 8820`) in microseconds with no model call.
- **Hallucination grounding gate:** Any LLM-proposed value is verified against the original user text; invented values are rejected and surfaced under `rejected_ungrounded`, while missing required parameters block execution via `missing_fields`.
- **Three runtime modes:** `offline` (zero API keys), `ollama` (local `llama3.2:3b` + `nomic-embed-text`), or `openai` (env-configurable `OPENAI_MODEL` / `OPENAI_EMBEDDING_MODEL`).

## Quick Start

### 1. Install dependencies

Using `uv`:
```bash
cd rag_tutorials/grounded_semantic_api_router
uv venv && uv pip install -r requirements.txt pytest
```

Or using `pip`:
```bash
cd rag_tutorials/grounded_semantic_api_router
pip install -r requirements.txt
```

### 2. Optional environment configuration

```bash
cp .env.example .env
# Edit .env only if you want to enable OpenAI or customize Ollama model IDs.
```

### 3. Run the Streamlit app or CLI

```bash
# Interactive Streamlit UI (works offline out of the box)
streamlit run app.py

# Or run from the terminal
python cli.py "Refund $25 on order 8820 because it arrived broken"
```

## Run Offline Unit Tests

No API keys or running services required:

```bash
pytest -v
# or
python -m unittest discover -s tests -v
```

## Full Production Reference

Want to see this pattern extended into a multi-tenant production stack with PostgreSQL `pgvector` HNSW indexes, Row-Level Security (RLS), Celery dataset generation, 20+ LLM providers, and CI retrieval eval gates? Check out [**NLPForge**](https://github.com/Iammilansoni/NLPForge).
