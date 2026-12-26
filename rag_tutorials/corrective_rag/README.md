# 🔄 Corrective RAG Agent
A sophisticated Retrieval-Augmented Generation (RAG) system that implements a corrective multi-stage workflow using LangGraph. This system combines document retrieval, relevance grading, query transformation, and web search to provide comprehensive and accurate responses.

## Features

- **Smart Document Retrieval**: Uses Qdrant vector store for efficient document retrieval
- **Document Relevance Grading**: Employs Claude Sonnet 5.5 to assess document relevance
- **Query Transformation**: Improves search results by optimizing queries when needed
- **Web Search Fallback**: Uses Tavily API for web search when local documents aren't sufficient
- **Multi-Model Approach**: Combines OpenAI embeddings and Claude Sonnet 5.5 for different tasks
- **Interactive UI**: Built with Streamlit for easy document upload and querying

## How to Run?

1. **Clone the Repository**:
   ```bash
   git clone https://github.com/Shubhamsaboo/awesome-llm-apps.git
   cd awesome-llm-apps/rag_tutorials/corrective_rag
   ```

2. **Install Dependencies**:
   ```bash
   pip install -r requirements.txt
   ```

3. **Set Up API Keys**:
   You'll need to obtain the following API keys:
   - [OpenAI API key](https://platform.openai.com/api-keys) (for embeddings)
   - [Anthropic API key](https://console.anthropic.com/settings/keys) (for Claude Sonnet 5.5 as LLM)
   - [Tavily API key](https://app.tavily.com/home) (optional, enables web search)
   - Qdrant Cloud Setup
      1. Visit [Qdrant Cloud](https://cloud.qdrant.io/)
      2. Create an account or sign in
      3. Create a new cluster
      4. Get your credentials:
         - Qdrant API Key: Found in API Keys section
         - Qdrant URL: Your cluster URL (format: `https://xxx-xxx.aws.cloud.qdrant.io`)

4. **Run the Application**:
   ```bash
   streamlit run corrective_rag.py
   ```

5. **Use the Application**:
   - Upload documents or provide URLs
   - Enter your questions in the query box
   - View the step-by-step Corrective RAG process
   - Get comprehensive answers

## Tech Stack

- **LangChain**: For RAG orchestration and chains
- **LangGraph**: For workflow management
- **Qdrant**: Vector database for document storage
- **Claude Sonnet 5.5**: Main language model for analysis and generation
- **OpenAI**: For document embeddings
- **Tavily**: For web search capabilities
- **Streamlit**: For the user interface

## Web search fallback

If local retrieval returns no documents or the grader rejects any of them, a
configured Tavily key enables a search with a rewritten query. The final answer
still uses the original question and combines accepted local documents with
usable web results. With no key, rewriting and web search are skipped. If no
evidence remains, the app reports this without calling the answer model.

Run the graph tests from this folder without live services or API keys.

```bash
uv run --no-project --with langchain-core==0.3.28 --with langgraph==0.2.53 \
  --with tavily-python==0.5.0 --with tenacity==8.5.0 python -m unittest -v test_web_fallback test_session_ingest
```

## Document storage

Each browser session stores its document in a Qdrant collection of its own,
named `rag-qdrant-<random id>`, so two users never read or replace each other's
document. A document is loaded and embedded once per session; a new URL or a
file with new content replaces the session's collection. The app does not delete
other collections: remove old `rag-qdrant-*` collections, and the shared
`rag-qdrant` collection of earlier versions, in Qdrant yourself.
