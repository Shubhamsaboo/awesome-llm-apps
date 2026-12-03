"""Stage 1 semantic API router using max-pool cosine similarity."""

from __future__ import annotations

import hashlib
import math
import os
import re
from dataclasses import dataclass
from typing import Protocol, Sequence

from catalog import ApiTemplate, DEFAULT_API_CATALOG, RouteCandidate

TOKEN_RE = re.compile(r"[a-z0-9]+")


class EmbeddingBackend(Protocol):
    """Protocol shared by offline local hashing and hosted embedding clients."""

    name: str

    def embed_texts(self, texts: Sequence[str]) -> list[list[float]]:
        """Return L2-normalized embedding vectors for `texts`."""


def cosine_similarity(vec_a: Sequence[float], vec_b: Sequence[float]) -> float:
    """Compute cosine similarity between two equal-length vectors."""
    dot = sum(a * b for a, b in zip(vec_a, vec_b))
    norm_a = math.sqrt(sum(a * a for a in vec_a))
    norm_b = math.sqrt(sum(b * b for b in vec_b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return dot / (norm_a * norm_b)


def _l2_normalize(vec: list[float]) -> list[float]:
    norm = math.sqrt(sum(v * v for v in vec))
    if norm == 0.0:
        return vec
    return [v / norm for v in vec]


def _feature_hash_index(feature: str, dim: int) -> tuple[int, float]:
    digest = hashlib.blake2b(feature.encode("utf-8"), digest_size=8).digest()
    raw = int.from_bytes(digest, "little")
    index = raw % dim
    sign = 1.0 if ((raw >> 63) & 1) == 0 else -1.0
    return index, sign


class LocalHashingEmbedding:
    """Deterministic, offline feature-hashing embedder using words and char 3-grams."""

    name = "local-hashing"

    def __init__(self, dim: int = 512) -> None:
        self.dim = dim

    def _embed_one(self, text: str) -> list[float]:
        vec = [0.0] * self.dim
        tokens = TOKEN_RE.findall(text.lower())
        for tok in tokens:
            idx, sign = _feature_hash_index(f"w:{tok}", self.dim)
            vec[idx] += sign * 1.5
            if len(tok) >= 3:
                for i in range(len(tok) - 2):
                    gram = tok[i : i + 3]
                    g_idx, g_sign = _feature_hash_index(f"c:{gram}", self.dim)
                    vec[g_idx] += g_sign * 0.5
        for first, second in zip(tokens, tokens[1:]):
            b_idx, b_sign = _feature_hash_index(f"b:{first}_{second}", self.dim)
            vec[b_idx] += b_sign * 1.2
        return _l2_normalize(vec)

    def embed_texts(self, texts: Sequence[str]) -> list[list[float]]:
        """Embed a batch of strings deterministically without network access."""
        return [self._embed_one(text) for text in texts]


class OpenAICompatibleEmbedding:
    """Embedding backend supporting OpenAI and OpenAI-compatible servers like Ollama."""

    def __init__(
        self,
        model: str,
        api_key: str,
        base_url: str | None = None,
        label: str = "openai",
    ) -> None:
        from openai import OpenAI

        self.model = model
        self.name = f"{label}:{model}"
        self._client = OpenAI(api_key=api_key, base_url=base_url, timeout=15.0)

    def embed_texts(self, texts: Sequence[str]) -> list[list[float]]:
        """Call `/embeddings` and L2-normalize each returned vector."""
        if not texts:
            return []
        response = self._client.embeddings.create(model=self.model, input=list(texts))
        return [_l2_normalize(list(item.embedding)) for item in response.data]


@dataclass(frozen=True)
class _IndexedUtterance:
    template_name: str
    utterance: str
    vector: list[float]


class SemanticApiRouter:
    """Routes plain-English requests to API templates via max-pool vector matching."""

    def __init__(
        self,
        catalog: Sequence[ApiTemplate] = DEFAULT_API_CATALOG,
        embedder: EmbeddingBackend | None = None,
        min_score: float = 0.22,
    ) -> None:
        self.embedder: EmbeddingBackend = embedder or LocalHashingEmbedding()
        self.min_score = min_score
        self.templates: dict[str, ApiTemplate] = {t.name: t for t in catalog}
        self._index: list[_IndexedUtterance] = []
        self._build_index(catalog)

    def _build_index(self, catalog: Sequence[ApiTemplate]) -> None:
        pairs: list[tuple[str, str]] = []
        for template in catalog:
            pairs.append((template.name, template.description))
            for example in template.examples:
                pairs.append((template.name, example))
        vectors = self.embedder.embed_texts([utterance for _, utterance in pairs])
        self._index = [
            _IndexedUtterance(template_name=name, utterance=utterance, vector=vec)
            for (name, utterance), vec in zip(pairs, vectors)
        ]

    def route(self, query: str, top_k: int = 3) -> tuple[ApiTemplate | None, list[RouteCandidate], bool]:
        """Rank API templates by max-pool similarity and abstain below `min_score`."""
        cleaned = query.strip()
        if not cleaned or not self._index:
            return None, [], True

        query_vec = self.embedder.embed_texts([cleaned])[0]
        best_per_template: dict[str, tuple[float, str]] = {}

        for entry in self._index:
            sim = cosine_similarity(query_vec, entry.vector)
            prev = best_per_template.get(entry.template_name)
            if prev is None or sim > prev[0]:
                best_per_template[entry.template_name] = (sim, entry.utterance)

        ranked = sorted(
            best_per_template.items(),
            key=lambda item: item[1][0],
            reverse=True,
        )[:top_k]

        candidates = [
            RouteCandidate(
                template_name=name,
                method=self.templates[name].method,
                path=self.templates[name].path,
                score=round(score, 4),
                matched_example=matched,
            )
            for name, (score, matched) in ranked
        ]
        if not candidates or candidates[0].score < self.min_score:
            return None, candidates, True

        return self.templates[candidates[0].template_name], candidates, False


def build_embedding_backend(mode: str = "offline") -> EmbeddingBackend:
    """Create the requested embedding backend from explicit mode and environment."""
    normalized = mode.strip().lower()
    if normalized == "openai":
        api_key = os.getenv("OPENAI_API_KEY", "").strip()
        if not api_key:
            raise RuntimeError("OPENAI_API_KEY is required for OpenAI embeddings.")
        model = os.getenv("OPENAI_EMBEDDING_MODEL", "text-embedding-3-small").strip()
        return OpenAICompatibleEmbedding(model=model, api_key=api_key, label="openai")

    if normalized == "ollama":
        base_url = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434/v1").strip()
        model = os.getenv("OLLAMA_EMBEDDING_MODEL", "nomic-embed-text").strip()
        return OpenAICompatibleEmbedding(
            model=model,
            api_key="ollama",
            base_url=base_url,
            label="ollama",
        )

    return LocalHashingEmbedding()
