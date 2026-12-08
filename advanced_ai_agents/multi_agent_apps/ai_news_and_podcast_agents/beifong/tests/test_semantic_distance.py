"""Offline checks: python -m unittest tests.test_semantic_distance."""

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import faiss
import numpy as np

from tools import embedding_search
from tests import embedding_search_test


class SemanticDistanceTests(unittest.TestCase):
    def test_faiss_distances_agree_with_independent_dot_products(self):
        query = np.array([[1.0, 0.0]], dtype=np.float32)
        vectors = np.array([[1.0, 0.0], [0.8, 0.6], [0.0, 1.0]], dtype=np.float32)
        for index in (faiss.IndexFlatL2(2), faiss.IndexHNSWFlat(2, 8)):
            index.add(vectors)
            distances, indices = index.search(query, len(vectors))
            for distance, index_id in zip(distances[0], indices[0]):
                expected = float(np.dot(query[0], vectors[index_id]))
                for convert in (
                    embedding_search.l2_distance_to_cosine_similarity,
                    embedding_search_test.l2_distance_to_cosine_similarity,
                ):
                    with self.subTest(index=type(index).__name__, vector=int(index_id), convert=convert.__module__):
                        self.assertAlmostEqual(convert(distance), expected, places=6)

    def test_semantic_filter_rejects_a_match_below_the_cosine_threshold(self):
        with tempfile.TemporaryDirectory() as directory:
            index_path = Path(directory) / "index.faiss"
            mapping_path = Path(directory) / "ids.npy"
            index = faiss.IndexFlatL2(2)
            index.add(np.array([[1.0, 0.0], [0.8, 0.6]], dtype=np.float32))
            faiss.write_index(index, str(index_path))
            np.save(mapping_path, np.array([1, 2]))
            articles = [
                {"id": 1, "title": "Exact match"},
                {"id": 2, "title": "Below threshold"},
            ]
            with (
                patch.object(embedding_search, "get_tracking_db_path", return_value="unused"),
                patch.object(embedding_search, "get_faiss_db_path", return_value=(str(index_path), str(mapping_path))),
                patch.object(embedding_search, "generate_query_embedding", return_value=([1.0, 0.0], None)),
                patch.object(embedding_search, "get_article_details", side_effect=lambda path, ids: [a for a in articles if a["id"] in ids]),
                patch.object(embedding_search, "get_source_names", return_value={}),
            ):
                output = embedding_search.embedding_search(None, "offline fixture")
            results = json.loads(output.split("results: ", 1)[1])
            self.assertEqual([result["id"] for result in results], [1])
            self.assertEqual(results[0]["similarity"], 1.0)


if __name__ == "__main__":
    unittest.main()
