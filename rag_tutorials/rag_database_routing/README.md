# 📠 RAG Agent with Database Routing

### 🎓 FREE Step-by-Step Tutorial
**👉 [Click here to follow our complete step-by-step tutorial](https://www.theunwindai.com/p/build-a-rag-agent-with-database-routing) to learn how multi-database RAG routing works.**

A Streamlit RAG app that routes user questions across three specialized Qdrant collections (**Product Information**, **Customer Support & FAQ**, and **Financial Information**) with an Agno router and a LangGraph DuckDuckGo fallback.

## Features

- **Specialized PDF Collections:** Upload PDFs into separate Qdrant collections for Products, Support, and Finance.
- **Two-Stage Routing:** Routes by vector similarity first and falls back to an Agno `OpenAIResponses` router (`gpt-6-luna` by default, override with `OPENAI_MODEL`) when similarity confidence is low.
- **Safe Web Fallback:** Only an explicit no-match invokes the LangGraph DuckDuckGo (`ddgs`) web research agent. Database and model errors stop the request instead of leaking questions to web search.

## Quick Start

1. Clone the repository and move into the app folder:

```bash
git clone https://github.com/Shubhamsaboo/awesome-llm-apps.git
cd awesome-llm-apps/rag_tutorials/rag_database_routing
```

2. Install the dependencies:

```bash
pip install -r requirements.txt
```

3. Run the Streamlit app:

```bash
# Optional: override the default OpenAI model (gpt-6-luna)
# export OPENAI_MODEL="gpt-6-luna"
streamlit run rag_database_routing.py
```

4. Enter your **OpenAI API Key**, **Qdrant URL**, and **Qdrant API Key** in the sidebar.
5. Upload PDFs into the matching tabs and ask questions.

## Offline Tests

```bash
pip install pytest
python -m pytest -v
```
