# 📠 RAG Agent with Database Routing

### 🎓 FREE Step-by-Step Tutorial
**👉 [Click here to follow our complete step-by-step tutorial](https://www.theunwindai.com/p/build-a-rag-agent-with-database-routing) to learn how multi-database RAG routing works.**

A Streamlit RAG app that routes user questions across three specialized Qdrant collections (**Product Information**, **Customer Support & FAQ**, and **Financial Information**) with an Agno router and a LangGraph DuckDuckGo fallback.

## Features

- **Specialized PDF Collections:** Upload PDFs into separate Qdrant collections for Products, Support, and Finance.
- **Session-Scoped Documents:** Each browser session stores its uploads in its own collections, so questions are only answered from documents uploaded in the same session.
- **Two-Stage Routing:** Routes by vector similarity first and falls back to an Agno `OpenAIResponses` router (`gpt-6-luna` by default, override with `OPENAI_MODEL`) when similarity confidence is low.
- **Safe Web Fallback:** Only an explicit no-match from the router invokes the LangGraph DuckDuckGo (`ddgs`) web research agent. Database and model errors stop the request, and so does a question the router assigns to a database this session has no documents in: the app asks you to upload documents there instead of sending the question to web search.
- **Deliberate Questions:** A question is processed only when you press **Ask**, never on a rerun caused by an upload or by deleting documents. Deleting the session's documents or changing the Qdrant destination empties the question box.
- **Honest Fallback Labels:** An answer is labelled as a web search result only when a search returned results. If the search cannot run or returns nothing, the answer is labelled as a general model response.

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
5. Upload PDFs into the matching tabs, type a question and press **Ask**.

## Session-Scoped Documents

Several browser sessions can share one Qdrant cluster. Each session stores its uploads in its own collections (`products_collection_<session id>`, `support_collection_<session id>`, `finance_collection_<session id>`), so questions are only answered from documents uploaded in the same session. A collection is created on the first upload to its tab.

Use **Delete this session's documents** in the sidebar to remove the session's collections from the cluster. Collections of sessions that were closed without deleting stay in the cluster until you remove them in Qdrant.

Clearing a credential field disconnects the app until it is filled in again. Changing the Qdrant URL or API key empties the upload widgets, so files chosen for one cluster are not indexed into another; switch back to the first cluster to query or delete what the session stored there. A database is used for routing only after an upload to it has been stored, and a collection created for an upload that fails is removed again.

## Offline Tests

The tests need no API keys or network; they use an in-memory Qdrant and mocked provider calls. `test_question_submission.py` drives the real page with Streamlit's `AppTest`, including the upload, ask and delete flow.

```bash
pip install pytest
python -m pytest -v
```
