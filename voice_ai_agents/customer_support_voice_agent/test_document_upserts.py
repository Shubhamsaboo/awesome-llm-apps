import sys
import unittest
from types import ModuleType, SimpleNamespace
from unittest.mock import MagicMock, patch


def module(name, **attributes):
    result = ModuleType(name)
    result.__dict__.update(attributes)
    return result


models = module("qdrant_client.http.models", PointStruct=SimpleNamespace,
                Distance=SimpleNamespace(COSINE="cosine"), VectorParams=MagicMock())
dependencies = {
    "firecrawl": module("firecrawl", FirecrawlApp=MagicMock()),
    "qdrant_client": module("qdrant_client", QdrantClient=MagicMock()),
    "qdrant_client.http": module("qdrant_client.http", models=models),
    "qdrant_client.http.models": models,
    "fastembed": module("fastembed", TextEmbedding=MagicMock()),
    "agents": module("agents", Agent=MagicMock(), Runner=MagicMock()),
    "openai": module("openai", AsyncOpenAI=MagicMock()),
    "streamlit": MagicMock(),
    "dotenv": module("dotenv", load_dotenv=lambda: None),
}
with patch.dict(sys.modules, dependencies):
    import customer_support_voice_agent as app


def page(url, content):
    return {"url": url, "content": content, "metadata": {"title": "Documentation"}}


class DocumentUpsertTests(unittest.TestCase):
    def setUp(self):
        self.points = {}
        self.client = MagicMock()
        self.client.upsert.side_effect = lambda *, collection_name, points: self.points.update(
            {point.id: point for point in points}
        )
        self.embedder = MagicMock()
        self.embedder.embed.side_effect = lambda texts: iter([
            SimpleNamespace(tolist=lambda: [0.1, 0.2]) for _ in texts
        ])

    def store(self, pages):
        app.store_embeddings(self.client, self.embedder, pages, "docs_embeddings")

    def test_repeated_initialization_does_not_duplicate_document_hits(self):
        pages = [page("https://example.com/auth", "Authentication docs"),
                 page("https://example.com/jobs", "Job docs")]
        self.store(pages)
        first_ids = set(self.points)
        self.store(pages)
        self.assertEqual(len(self.points), 2)
        self.assertEqual(set(self.points), first_ids)

    def test_changed_source_replaces_its_payload_without_stale_neighbors(self):
        self.store([page("https://example.com/auth", "Old authentication method")])
        original_id, = self.points
        self.store([page("https://example.com/auth", "Updated authentication method")])
        self.assertEqual(list(self.points), [original_id])
        self.assertEqual(self.points[original_id].payload["content"], "Updated authentication method")

    def test_missing_urls_keep_distinct_content_stable(self):
        pages = [page("", "First page"), page("", "Second page")]
        self.store(pages)
        self.store(pages)
        self.assertEqual(len(self.points), 2)
        self.assertEqual({point.payload["content"] for point in self.points.values()}, {"First page", "Second page"})

    def test_blank_pages_do_not_use_embedding_or_upsert_requests(self):
        self.store([page("https://example.com/empty", " \n"), page("", "")])
        self.embedder.embed.assert_not_called()
        self.client.upsert.assert_not_called()


if __name__ == "__main__":
    unittest.main()
