# 🛟 Multi-Turn Support & Auto-Refund Escalation Agent

A stateful customer support and auto-refund escalation agent built with **LangGraph**, **LangChain**, **local Policy RAG**, and **Human-in-the-Loop (`interrupt()`)**.

## Architecture

```text
START -> classify_intent -> policy_rag ─┬─ (policy/general) ──────────────▶ respond -> END
                                        └─ (order/refund/escalation) -> execute_tool
                                                                           ├─ (auto/lookup) -> respond -> END
                                                                           └─ (high-value/escalation)
                                                                                 -> human_escalation [interrupt()]
                                                                                 -> respond -> END
```

- **Deterministic Store & Rules (`src/store.py`)**: Sample multi-currency orders (`ORD-1001`–`ORD-1005` across `USD`/`INR`), ticket creation, and per-currency refund eligibility checks (`$50 USD`, `€45 EUR`, `£40 GBP`, `₹4000 INR`).
- **Local Policy RAG (`src/policy_rag.py`)**: BM25-style retrieval over local Markdown policy files in `policies/` (no external vector database required).
- **LangGraph StateGraph (`src/support_graph.py`)**: Multi-turn memory via `MemorySaver` (`thread_id`), conditional routing, and `interrupt()` supervisor approval for high-value refunds or escalations.
- **FastAPI REST API (`api.py`)**: `/chat`, `/approve`, `/orders`, and `/tickets` endpoints so React, Node.js, or Java/Spring Boot apps can integrate over HTTP.

## Setup & Run

1. **Install dependencies with `uv`:**
   ```bash
   cd advanced_ai_agents/single_agent_apps/ai_support_escalation_agent
   uv sync
   ```

2. **Configure environment variables:**
   ```bash
   cp .env.example .env
   ```
   Set `OPENAI_API_KEY` (and optionally `OPENAI_MODEL`, defaults to `gpt-6-luna`, and `REFUND_APPROVAL_THRESHOLD`, defaults to `50.0`).

3. **Run the Streamlit app:**
   ```bash
   uv run streamlit run app.py
   ```

4. **Or run the FastAPI REST API (for any external SDK/frontend):**
   ```bash
   uv run uvicorn api:app --reload
   ```
   Endpoints: `POST /chat`, `POST /approve`, `GET /orders`, `GET /tickets`, `GET /health`.

5. **Run offline unit tests (no API key required):**
   ```bash
   uv run pytest -v
   ```

## Example Prompts
- *"What is your return window for damaged items?"* (Policy RAG route)
- *"Check status of ORD-1001"* → follow up with *"Please refund it"* (Multi-turn memory + auto-approved refund `<= $50`)
- *"I want a refund for ORD-1002"* (Triggers LangGraph `interrupt()` for supervisor approval because `$249 > $50`)
