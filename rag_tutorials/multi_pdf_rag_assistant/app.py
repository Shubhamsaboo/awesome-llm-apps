"""Multi-PDF RAG Assistant.

Upload several PDFs, build a FAISS index with local Hugging Face embeddings,
and ask questions answered by an LLM with page-level source citations.

Author: Rishit Jain (https://github.com/Rishit260718)
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

import gradio as gr
from dotenv import load_dotenv
from langchain_community.document_loaders import PyPDFLoader
from langchain_community.embeddings import HuggingFaceEmbeddings
from langchain_community.vectorstores import FAISS
from langchain_core.documents import Document
from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate
from langchain_openai import ChatOpenAI
from langchain_text_splitters import RecursiveCharacterTextSplitter

load_dotenv()

DEFAULT_EMBEDDING_MODEL = "sentence-transformers/all-MiniLM-L6-v2"
DEFAULT_LLM_MODEL = "gpt-4o-mini"
CHUNK_SIZE = 1_000
CHUNK_OVERLAP = 150
TOP_K = 4

PROMPT = ChatPromptTemplate.from_template(
    """You are a careful research assistant. Answer the question using ONLY
the context below. Cite sources inline like [filename.pdf, p. 3] for every
claim. If the context does not contain the answer, say so plainly instead
of guessing.

Context:
{context}

Question: {question}

Answer:"""
)


@dataclass
class IndexedCorpus:
    """A built FAISS index plus the files it came from."""

    store: FAISS
    sources: list[str]
    chunk_count: int


def load_pdfs(file_paths: list[str]) -> list[Document]:
    """Load PDFs page by page, tagging each page with its file name."""
    documents: list[Document] = []
    for path in file_paths:
        name = Path(path).name
        for page in PyPDFLoader(path).load():
            if page.page_content.strip():
                page.metadata["source_file"] = name
                # PyPDFLoader pages are 0-based; humans cite 1-based pages.
                page.metadata["page_number"] = int(page.metadata.get("page", 0)) + 1
                documents.append(page)
    return documents


def split_documents(documents: list[Document]) -> list[Document]:
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=CHUNK_SIZE,
        chunk_overlap=CHUNK_OVERLAP,
        separators=["\n\n", "\n", ". ", " ", ""],
    )
    return splitter.split_documents(documents)


def format_context(chunks: list[Document]) -> str:
    """Render retrieved chunks with citation headers for the prompt."""
    blocks = []
    for chunk in chunks:
        source = chunk.metadata.get("source_file", "unknown.pdf")
        page = chunk.metadata.get("page_number", "?")
        blocks.append(f"[{source}, p. {page}]\n{chunk.page_content}")
    return "\n\n---\n\n".join(blocks)


def format_citations(chunks: list[Document]) -> str:
    """Build a deduplicated source list shown under each answer."""
    seen: list[str] = []
    for chunk in chunks:
        label = (
            f"{chunk.metadata.get('source_file', 'unknown.pdf')} "
            f"(page {chunk.metadata.get('page_number', '?')})"
        )
        if label not in seen:
            seen.append(label)
    if not seen:
        return ""
    return "\n\n**Sources:** " + " · ".join(seen)


def build_index(file_paths: list[str] | None) -> tuple[IndexedCorpus | None, str]:
    """Gradio callback: index the uploaded PDFs."""
    if not file_paths:
        return None, "⚠️ Please upload at least one PDF first."
    try:
        documents = load_pdfs(file_paths)
    except Exception as exc:  # unreadable / corrupt PDF
        return None, f"❌ Could not read the uploaded PDF(s): {exc}"
    if not documents:
        return None, "❌ No extractable text found. Scanned image PDFs need OCR first."

    chunks = split_documents(documents)
    embedding_model = os.getenv("EMBEDDING_MODEL", DEFAULT_EMBEDDING_MODEL)
    embeddings = HuggingFaceEmbeddings(model_name=embedding_model)
    store = FAISS.from_documents(chunks, embeddings)
    sources = sorted({Path(p).name for p in file_paths})
    corpus = IndexedCorpus(store=store, sources=sources, chunk_count=len(chunks))
    return corpus, (
        f"✅ Indexed {len(sources)} file(s) into {len(chunks)} chunks. "
        "Ask a question below."
    )


def answer_question(
    question: str, corpus: IndexedCorpus | None
) -> str:
    """Gradio callback: retrieve, then answer with citations."""
    if corpus is None:
        return "⚠️ Upload PDFs and click **Build Index** before asking questions."
    if not question.strip():
        return "⚠️ Please type a question."
    if not os.getenv("OPENAI_API_KEY"):
        return (
            "❌ `OPENAI_API_KEY` is not set. Copy `.env.example` to `.env`, "
            "add your key, and restart the app."
        )

    chunks = corpus.store.similarity_search(question, k=TOP_K)
    if not chunks:
        return "I could not find anything relevant in the uploaded documents."

    llm = ChatOpenAI(
        model=os.getenv("OPENAI_MODEL", DEFAULT_LLM_MODEL),
        temperature=0,
        timeout=60,
    )
    chain = PROMPT | llm | StrOutputParser()
    try:
        answer = chain.invoke(
            {"context": format_context(chunks), "question": question}
        )
    except Exception as exc:
        return f"❌ The LLM call failed: {exc}"
    return answer + format_citations(chunks)


def build_ui() -> gr.Blocks:
    with gr.Blocks(title="Multi-PDF RAG Assistant") as demo:
        gr.Markdown(
            "# 📚 Multi-PDF RAG Assistant\n"
            "Upload multiple PDFs, build a FAISS index with local embeddings, "
            "and get answers with page-level citations."
        )
        corpus_state = gr.State(None)
        with gr.Row():
            files = gr.File(
                label="Upload PDFs",
                file_types=[".pdf"],
                file_count="multiple",
                type="filepath",
            )
            with gr.Column():
                build_button = gr.Button("Build Index", variant="primary")
                status = gr.Markdown("No documents indexed yet.")
        question = gr.Textbox(
            label="Your question",
            placeholder="What do these documents say about…?",
        )
        ask_button = gr.Button("Ask", variant="primary")
        answer = gr.Markdown(label="Answer")

        build_button.click(
            build_index, inputs=files, outputs=[corpus_state, status]
        )
        ask_button.click(
            answer_question, inputs=[question, corpus_state], outputs=answer
        )
        question.submit(
            answer_question, inputs=[question, corpus_state], outputs=answer
        )
    return demo


if __name__ == "__main__":
    build_ui().launch()
