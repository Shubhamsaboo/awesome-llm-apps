# 🤔 Agentic RAG with Gemini Flash Thinking

A RAG Agentic system built with Gemini Helium (reasoning is built into current Flash models), Qdrant for vector storage, and Agno for agent orchestration. This application features intelligent query rewriting, document processing, and web search fallback capabilities to provide comprehensive AI-powered responses.

The Gemini model defaults to `gemini-helium` and can be overridden with the `GEMINI_MODEL` environment variable.

Embeddings default to `gemini-embedding-2` and can be overridden with the `GEMINI_EMBEDDING_MODEL` environment variable. Each embedding model has its own Qdrant collection, so add your documents again after changing it. Text is sent in the prompt format of `gemini-embedding-2`, so pick a model that uses the same format.

## Features

- **Document Processing**
  - PDF document upload and processing
  - Web page content extraction
  - Automatic text chunking and embedding
  - Vector storage in Qdrant cloud

- **Intelligent Querying**
  - Query rewriting for better retrieval
  - RAG-based document retrieval
  - Similarity search with threshold filtering
  - Automatic fallback to web search
  - Source attribution for answers

- **Advanced Capabilities**
  - Exa AI web search integration
  - Custom domain filtering for web search
  - Context-aware response generation
  - Chat history management
  - Query reformulation agent

- **Model Specific Features**
  - Gemini Helium for chat and reasoning (override with `GEMINI_MODEL`)
  - Gemini Embedding 2 for vector embeddings
  - Agno Agent framework for orchestration
  - Streamlit-based interactive interface

## Prerequisites

### 1. Google API Key
1. Go to [Google AI Studio](https://aistudio.google.com/apikey)
2. Sign up or log in to your account
3. Create a new API key

### 2. Qdrant Cloud Setup
1. Visit [Qdrant Cloud](https://cloud.qdrant.io/)
2. Create an account or sign in
3. Create a new cluster
4. Get your credentials:
   - Qdrant API Key: Found in API Keys section
   - Qdrant URL: Your cluster URL (format: `https://xxx-xxx.cloud.qdrant.io`)

### 3. Exa AI API Key (Optional)
1. Visit [Exa AI](https://exa.ai)
2. Sign up for an account
3. Generate an API key for web search capabilities

## How to Run

1. Clone the repository:
```bash
git clone https://github.com/Shubhamsaboo/awesome-llm-apps.git
cd awesome-llm-apps/rag_tutorials/gemini_agentic_rag
```

2. Install dependencies:
```bash
pip install -r requirements.txt
```

3. Run the application:
```bash
streamlit run agentic_rag_gemini.py
```

## Offline Tests

Run from the repository root:

```bash
python -m unittest discover -s rag_tutorials/gemini_agentic_rag -p 'test_embedding_model.py' -v
```

The tests mock the Gemini HTTP calls and use an in-memory Qdrant database, so no API keys are needed.

## Usage

1. Configure API keys in the sidebar:
   - Enter your Google API key
   - Add Qdrant credentials
   - (Optional) Add Exa AI key for web search

2. Upload documents:
   - Use the file uploader for PDFs
   - Enter URLs for web content

3. Ask questions:
   - Type your query in the chat interface
   - View rewritten queries and sources
   - See web search results when relevant

4. Manage your session:
   - Clear chat history as needed
   - Configure web search domains
   - Monitor processed documents
