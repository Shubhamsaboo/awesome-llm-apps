"""Retrieval decisions must use the full score even when displayed scores tie."""

import os
import unittest
from unittest.mock import patch

from rag_store import MultimodalRagStore, RackChunk, RackSource


class RetrievalRankingTests(unittest.TestCase):
    def setUp(self):
        with patch.dict(os.environ, {"GOOGLE_API_KEY": ""}):
            self.store = MultimodalRagStore(dimensions=2)

    def add_source(self, name, offsets):
        self.store.sources.append(RackSource(name, name, "text", name, len(offsets)))
        for index, offset in enumerate(offsets):
            key = f"{name}-{index}"
            self.store.chunks.append(RackChunk(key, name, name, "text", key, [1.0, offset]))

    def retrieve(self, limit):
        with patch.object(self.store, "_embed_text", return_value=[1.0, 0.0]):
            return self.store.retrieval_tool("query", top_k=limit)["matches"]

    def test_best_evidence_within_a_source_precedes_rounding(self):
        self.add_source("paper", [0.009, 0.004])
        (match,) = self.retrieve(1)
        self.assertEqual(match["evidence"], "paper-1")
        self.assertEqual(match["similarity"], 1.0)

    def test_top_k_precedes_rounding_and_exact_ties_stay_stable(self):
        self.add_source("weaker", [0.009])
        self.add_source("first", [0.004])
        self.add_source("second", [0.004])
        matches = self.retrieve(2)
        self.assertEqual([m["citation"] for m in matches], ["first", "second"])
        self.assertEqual([m["similarity"] for m in matches], [1.0, 1.0])
