# 📚 Multi-PDF RAG Assistant

Ask questions across **multiple PDFs at once** and get answers grounded in the
documents, with **page-level citations** for every claim.

Built with LangChain, FAISS, local Hugging Face embeddings, and a Gradio UI —
embeddings run on your CPU, so the only API key you need is for the chat model.

## Features

- 📄 **Multi-file upload** — index several PDFs into one searchable corpus
- 🧬 **Local embeddings** — `sentence-transformers/all-MiniLM-L6-v2` by default, no embedding API key or cost
- 🔎 **FAISS vector search** — fast similarity retrieval over chunked pages
- 📎 **Citations** — answers cite `[filename.pdf, p. 3]` inline and list sources below
- 🙅 **Honest refusals** — if the answer is not in the documents, it says so instead of hallucinating
- ⚙️ **Env-configurable models** — swap the chat or embedding model via `.env`

## Architecture

```
PDFs ──► PyPDFLoader (page-level, source-tagged)
     ──► RecursiveCharacterTextSplitter (1000 chars, 150 overlap)
     ──► Hugging Face embeddings (local)
     ──► FAISS index
Question ──► similarity search (top 4 chunks)
         ──► LLM prompt with citation headers
         ──► grounded answer + source list
```

## Setup

```bash
git clone https://github.com/Shubhamsaboo/awesome-llm-apps.git
cd awesome-llm-apps/rag_tutorials/multi_pdf_rag_assistant

# Install dependencies (uv recommended)
uv sync
# or: pip install gradio langchain-community langchain-openai \
#       langchain-text-splitters faiss-cpu sentence-transformers pypdf python-dotenv

# Configure your key
cp .env.example .env
# edit .env and set OPENAI_API_KEY
```

## Usage

```bash
uv run python app.py
# or: python app.py
```

1. Upload one or more PDFs.
2. Click **Build Index** and wait for the confirmation.
3. Ask a question — the answer cites the exact file and page it came from.

## Configuration

| Variable | Required | Default | Purpose |
| --- | --- | --- | --- |
| `OPENAI_API_KEY` | Yes | — | Chat model API key |
| `OPENAI_MODEL` | No | `gpt-4o-mini` | Chat model ID |
| `EMBEDDING_MODEL` | No | `sentence-transformers/all-MiniLM-L6-v2` | Local embedding model |

## Tests

Offline unit tests (no API keys or network needed):

```bash
uv run pytest tests/
```

## Tech Stack

Python · LangChain · FAISS · Hugging Face Sentence Transformers · OpenAI · Gradio · PyPDF

## Author

**Rishit Jain** — final-year BCA student at LNCT University building RAG pipelines
and LLM-powered applications.

- GitHub: [@Rishit260718](https://github.com/Rishit260718)
- LinkedIn: [linkedin.com/in/rishitjain-ai](https://www.linkedin.com/in/rishitjain-ai)
