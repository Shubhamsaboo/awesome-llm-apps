import asyncio
import os
import sys
import tempfile
import unittest
from types import ModuleType, SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch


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
    "agents": module("agents", Agent=MagicMock(), Runner=MagicMock(),
                     RunConfig=SimpleNamespace, OpenAIProvider=SimpleNamespace),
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


class SetupTests(unittest.TestCase):
    def initialize(self, pages):
        class State(dict):
            __getattr__, __setattr__ = dict.__getitem__, dict.__setitem__

        st = MagicMock()
        st.session_state = State(
            qdrant_url="q", qdrant_api_key="q", firecrawl_api_key="f", openai_api_key="o",
            doc_url="https://docs.test", selected_voice="coral", setup_complete=False)
        st.text_input.side_effect = lambda label, value="", **kwargs: value
        st.selectbox.return_value = "coral"
        st.button.return_value = True
        with patch.object(app, "st", st), \
             patch.object(app, "setup_qdrant_collection", return_value=(MagicMock(), MagicMock())), \
             patch.object(app, "crawl_documentation", return_value=pages), \
             patch.object(app, "store_embeddings") as store:
            app.sidebar_config()
        return st.session_state, store

    def test_blank_page_does_not_stop_setup(self):
        for blank in (None, "", " \n"):
            with self.subTest(blank=blank):
                state, store = self.initialize([page("a", blank), page("b", "Useful")])
                self.assertTrue(state.setup_complete)
                store.assert_called_once()

    def test_setup_needs_one_page_with_content(self):
        for pages in ([], [page("a", None), page("b", " ")]):
            with self.subTest(pages=pages):
                state, store = self.initialize(pages)
                self.assertFalse(state.setup_complete)
                store.assert_not_called()


class SessionKeyTests(unittest.TestCase):
    def test_each_run_uses_its_own_key(self):
        seen = []

        async def run(agent, text, *, run_config):
            seen.append((run_config.model_provider.api_key, run_config.tracing["api_key"]))
            await asyncio.sleep(0)
            return SimpleNamespace(final_output="answer")

        speech = MagicMock()
        speech.audio.speech.create = AsyncMock(return_value=SimpleNamespace(content=b"mp3"))
        client = MagicMock()
        client.query_points.return_value.points = [SimpleNamespace(payload={"url": "u", "content": "c"})]

        async def ask(key):
            embedder = MagicMock()
            embedder.embed.return_value = [MagicMock()]
            processor, tts = app.setup_agents()
            return await app.process_query("q", client, embedder, processor, tts, "docs", key)

        async def both():
            return await asyncio.gather(ask("key-a"), ask("key-b"))

        with tempfile.TemporaryDirectory() as directory, \
             patch.dict(os.environ, OPENAI_API_KEY="server"), \
             patch.object(app.tempfile, "gettempdir", return_value=directory), \
             patch.object(app, "Runner", SimpleNamespace(run=run)), \
             patch.object(app, "AsyncOpenAI", return_value=speech):
            results = asyncio.run(both())
            self.assertEqual(os.environ["OPENAI_API_KEY"], "server")
        self.assertEqual([r["status"] for r in results], ["success"] * 2, results)
        self.assertEqual(sorted(seen), [("key-a", "key-a")] * 2 + [("key-b", "key-b")] * 2)


if __name__ == "__main__":
    unittest.main()
