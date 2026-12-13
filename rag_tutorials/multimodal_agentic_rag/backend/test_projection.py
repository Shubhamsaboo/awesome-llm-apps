"""Geometry and API coverage for the embedding-space projection."""

import asyncio
import copy
import math
import os
import unittest
from unittest.mock import AsyncMock, patch

import httpx
from fastapi.testclient import TestClient
from google import genai
from google.genai import types

import server
from rag_store import MultimodalRagStore


class ProjectionGeometryTests(unittest.TestCase):
    def make_store(self, dimensions):
        with patch.dict(os.environ, {"GOOGLE_API_KEY": ""}):
            return MultimodalRagStore(dimensions=dimensions)

    def test_empty_singleton_and_identical_vectors_have_finite_centered_points(self):
        for dimensions in (1, 2, 768):
            with self.subTest(dimensions=dimensions):
                store = self.make_store(dimensions)
                self.assertEqual(store._pca_projection({}), {})
                for vectors in (
                    {"one": [0.25] * dimensions},
                    {str(i): [0.25] * dimensions for i in range(4)},
                    {str(i): [0.0] * dimensions for i in range(4)},
                ):
                    actual = store._pca_projection(vectors)
                    self.assertEqual(list(actual), list(vectors))
                    for point in actual.values():
                        self.assertEqual(point, {"x": 0.0, "y": 0.0, "z": 0.0})

    def test_three_axis_geometry_preserves_distances_and_radius(self):
        store = self.make_store(768)
        vectors = {}
        radii = (4.0, 2.0, 1.0)
        for axis, radius in enumerate(radii):
            for sign in (-1, 1):
                vector = [0.0] * store.dimensions
                vector[axis] = sign * radius
                vectors[f"{axis}:{sign}"] = vector
        original = copy.deepcopy(vectors)
        actual = store._pca_projection(vectors)
        self.assertEqual(vectors, original)
        self.assertEqual(list(actual), list(vectors))
        scale = 2.65 / max(radii)
        for left, left_vector in vectors.items():
            for right, right_vector in vectors.items():
                expected_distance = math.dist(left_vector, right_vector) * scale
                actual_distance = math.dist(actual[left].values(), actual[right].values())
                self.assertAlmostEqual(actual_distance, expected_distance, delta=0.0002)
        self.assertAlmostEqual(max(math.hypot(*point.values()) for point in actual.values()), 2.65, places=4)

    def test_translation_and_positive_uniform_scaling_preserve_projection(self):
        store = self.make_store(8)
        vectors = {
            f"source-{row}": [math.sin((row + 1) * (column + 1) * 0.31) for column in range(8)]
            for row in range(12)
        }
        expected = store._pca_projection(vectors)
        for scale, offset in ((1.0, 7.0), (2.0, 0.0), (0.5, -3.0)):
            with self.subTest(scale=scale, offset=offset):
                actual = store._pca_projection({
                    key: [scale * value + offset for value in vector]
                    for key, vector in vectors.items()
                })
                for key in expected:
                    for axis in ("x", "y", "z"):
                        self.assertAlmostEqual(actual[key][axis], expected[key][axis], delta=0.0001)


class ProjectionApiTests(unittest.TestCase):
    def test_ingestion_space_and_retrieval_use_the_real_store_and_embedding_sdk(self):
        vectors = [[sign if column == axis else 0.0 for column in range(768)]
                   for axis in range(3) for sign in (1.0, -1.0)]
        replies = iter(vectors + [vectors[0]])
        requests = []

        def embed(request):
            self.assertEqual(request.url.host, "embedding.invalid")
            self.assertIn("embed", request.url.path.lower())
            requests.append(request)
            return httpx.Response(200, json={"embeddings": [{"values": next(replies)}]})

        http_client = httpx.Client(transport=httpx.MockTransport(embed))
        async_http_client = httpx.AsyncClient(transport=httpx.MockTransport(embed))
        sdk = genai.Client(api_key="offline-test-key", http_options=types.HttpOptions(
            base_url="https://embedding.invalid", httpx_client=http_client,
            httpx_async_client=async_http_client,
        ))
        with patch.dict(os.environ, {"GOOGLE_API_KEY": ""}):
            store = MultimodalRagStore()
        store.client = sdk
        try:
            with patch.object(server, "RAG_STORE", store), TestClient(server.app) as client:
                for index in range(6):
                    response = client.post("/sources/text", json={
                        "title": f"Source {index}", "text": f"Evidence {index}",
                    })
                    self.assertEqual(response.status_code, 200, response.text)
                response = client.get("/space")
                self.assertEqual(response.status_code, 200, response.text)
                space = response.json()
                self.assertEqual(len(space["sources"]), 6)
                self.assertEqual(len(space["points"]), 6)
                for point in space["points"]:
                    self.assertTrue(all(math.isfinite(value) for value in point["projection"].values()))
                with patch.object(server, "_run_adk_agent", new=AsyncMock(return_value="Offline answer")):
                    response = client.post("/ask", json={"question": "Evidence 0", "top_k": 2})
                self.assertEqual(response.status_code, 200, response.text)
                result = response.json()
                self.assertEqual(result["answer"], "Offline answer")
                self.assertEqual(result["matches"][0]["title"], "Source 0")
                self.assertEqual(result["matches"][0]["score"], 1.0)
                self.assertEqual(len(result["space"]["points"]), 6)
                self.assertEqual(len(requests), 7)
        finally:
            asyncio.run(sdk.aio.aclose())
            sdk.close()
            http_client.close()


if __name__ == "__main__":
    unittest.main()
