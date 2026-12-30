# 🏠 AI Real Estate Agent Team

### 🎓 FREE Step-by-Step Tutorial
**👉 [Click here to follow our complete step-by-step tutorial](https://www.theunwindai.com/p/build-an-ai-real-estate-agent-team) to learn how this real estate agent team is built.**

A Streamlit property search and analysis app that extracts structured real estate listings using **Firecrawl** and runs two Agno agents — **Market Analysis** and **Property Valuation** — using either **Google Gemini (`gemini-helium`)** in the cloud or **Ollama (`gpt-oss:20b`)** locally.

In both versions, **Average Price** treats `$1.2 million`, `$1.2M` and
`$1,200,000` as the same amount. Listings keep their original price text.

## Project Structure

- [`real_estate_core.py`](real_estate_core.py) — Shared Firecrawl extraction, Market Analysis & Property Valuation agents, and Streamlit UI.
- [`ai_real_estate_agent_team.py`](ai_real_estate_agent_team.py) — Cloud entry point using `gemini-helium` (override with `GEMINI_MODEL`).
- [`local_ai_real_estate_agent_team.py`](local_ai_real_estate_agent_team.py) — Local entry point using Ollama `gpt-oss:20b` (override with `OLLAMA_MODEL`).

## Quick Start

1. Clone the repository and install dependencies:

```bash
git clone https://github.com/Shubhamsaboo/awesome-llm-apps.git
cd awesome-llm-apps/advanced_ai_agents/multi_agent_apps/agent_teams/ai_real_estate_agent_team
pip install -r requirements.txt
```

2. Run either version:

### Cloud Version (Gemini)

```bash
# Optional: override the default Gemini model (gemini-helium)
# export GEMINI_MODEL="gemini-helium"
streamlit run ai_real_estate_agent_team.py
```

Enter your [Google AI Studio](https://aistudio.google.com/apikey) and [Firecrawl](https://firecrawl.dev) API keys in the sidebar (or set `GOOGLE_API_KEY` and `FIRECRAWL_API_KEY` in `.env`).

### Local Version (Ollama)

```bash
ollama pull gpt-oss:20b
# Optional: override the default Ollama model
# export OLLAMA_MODEL="gpt-oss:20b"
streamlit run local_ai_real_estate_agent_team.py
```

Enter your Firecrawl API key in the sidebar (or set `FIRECRAWL_API_KEY` in `.env`).

## Offline Tests

```bash
pip install pytest
python -m pytest -v
```
