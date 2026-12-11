"""Offline contracts for embedding responses before they enter the index."""

import unittest

from rag import InMemoryVectorStore


class Backend:
    name = "fixture"

    def __init__(self, vector):
        self.vector = vector

    async def embed_documents(self, texts):
        return [self.vector[:] for _ in texts]

    async def embed_query(self, text):
        return self.vector[:]


class EmbeddingValueTests(unittest.IsolatedAsyncioTestCase):
    async def test_invalid_document_vectors_leave_existing_index_searchable(self):
        for vector in ([], [float("nan"), 0], [0, float("inf")], [-float("inf"), 0]):
            with self.subTest(vector=vector):
                backend = Backend([1, 0])
                store = InMemoryVectorStore(backend)
                await store.add_document("original", "valid evidence")
                backend.vector = vector
                with self.assertRaises(ValueError):
                    await store.add_document("invalid", "unusable evidence")
                self.assertEqual(store.sources, ("original",))
                self.assertEqual(store.count, 1)
                backend.vector = [1, 0]
                results = await store.search("evidence")
                self.assertEqual(results[0].score, 1.0)

    async def test_empty_vectors_cannot_initialize_index(self):
        store = InMemoryVectorStore(Backend([]))
        with self.assertRaises(ValueError):
            await store.add_document("empty", "evidence")
        self.assertEqual(store.count, 0)

    async def test_invalid_query_vectors_are_rejected(self):
        backend = Backend([1, 0])
        store = InMemoryVectorStore(backend)
        await store.add_document("document", "evidence")
        for vector in ([float("nan"), 0], [0, float("inf")]):
            backend.vector = vector
            with self.subTest(vector=vector), self.assertRaises(ValueError):
                await store.search("evidence")

    async def test_large_finite_vectors_retain_cosine_similarity(self):
        store = InMemoryVectorStore(Backend([1e20, 1e20]))
        await store.add_document("large", "evidence")
        results = await store.search("evidence")
        self.assertEqual(results[0].score, 1.0)

    async def test_zero_vectors_remain_supported(self):
        store = InMemoryVectorStore(Backend([0, 0]))
        await store.add_document("empty terms", "the and")
        self.assertEqual((await store.search("the"))[0].score, 0.0)


if __name__ == "__main__":
    unittest.main()
