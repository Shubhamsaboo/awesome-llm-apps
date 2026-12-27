"""Deterministic local Markdown policy RAG retriever (no external vector DB required)."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from pathlib import Path

TOKEN_PATTERN = re.compile(r"[a-z0-9]+")
DEFAULT_POLICIES_DIR = Path(__file__).resolve().parent.parent / "policies"


@dataclass(frozen=True)
class PolicyChunk:
    source: str
    section: str
    content: str


def _tokenize(text: str) -> list[str]:
    return TOKEN_PATTERN.findall((text or "").lower())


def load_policy_chunks(policies_dir: Path | None = None) -> list[PolicyChunk]:
    """Load Markdown files from policies_dir and split them by '##' headings."""
    directory = policies_dir or DEFAULT_POLICIES_DIR
    if not directory.exists():
        return []

    chunks: list[PolicyChunk] = []
    for md_file in sorted(directory.glob("*.md")):
        raw = md_file.read_text(encoding="utf-8")
        sections = re.split(r"(?m)^##\s+", raw)
        doc_title = sections[0].strip().lstrip("# ").strip() or md_file.stem
        for block in sections[1:]:
            lines = block.strip().splitlines()
            if not lines:
                continue
            heading = lines[0].strip()
            body = "\n".join(lines[1:]).strip()
            if body:
                chunks.append(PolicyChunk(source=md_file.name, section=f"{doc_title} — {heading}", content=body))
    return chunks


def retrieve_policies(query: str, policies_dir: Path | None = None, top_k: int = 3) -> list[PolicyChunk]:
    """Rank policy chunks using BM25-style TF-IDF overlap against the user query."""
    chunks = load_policy_chunks(policies_dir)
    query_tokens = _tokenize(query)
    if not chunks or not query_tokens:
        return []

    doc_tokens = [_tokenize(f"{c.section} {c.content}") for c in chunks]
    num_docs = len(doc_tokens)
    avg_len = sum(len(t) for t in doc_tokens) / num_docs

    doc_freq: dict[str, int] = {}
    for tokens in doc_tokens:
        for tok in set(tokens):
            doc_freq[tok] = doc_freq.get(tok, 0) + 1

    scored: list[tuple[float, PolicyChunk]] = []
    k1, b = 1.5, 0.75
    for chunk, tokens in zip(chunks, doc_tokens):
        if not tokens:
            continue
        tf_map: dict[str, int] = {}
        for tok in tokens:
            tf_map[tok] = tf_map.get(tok, 0) + 1
        score = 0.0
        for q_tok in set(query_tokens):
            tf = tf_map.get(q_tok, 0)
            if tf == 0:
                continue
            df = doc_freq.get(q_tok, 0)
            idf = math.log(1 + (num_docs - df + 0.5) / (df + 0.5))
            denom = tf + k1 * (1 - b + b * (len(tokens) / avg_len))
            score += idf * ((tf * (k1 + 1)) / denom)
        if score > 0:
            scored.append((score, chunk))

    scored.sort(key=lambda item: item[0], reverse=True)
    return [chunk for _, chunk in scored[:top_k]]
