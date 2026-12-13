"""Requests remain responsive while another request waits for embeddings."""

import asyncio
import os
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import AsyncMock, patch

import httpx
from fastapi.testclient import TestClient
from google import genai
from google.genai import types

import server
from rag_store import MultimodalRagStore


class ConcurrentRequestTests(unittest.TestCase):
    def setUp(self):
        self.entered = threading.Event()
        self.release = threading.Event()
        self.blocked_calls = 0
        self.block_after = 1
        self.matches = lambda body: False
        self.fail = False

        def embed(request):
            self.assertEqual(request.url.host, "embedding.invalid")
            body = request.content.decode()
            if self.matches(body):
                self.blocked_calls += 1
                if self.blocked_calls == self.block_after:
                    self.entered.set()
                    if not self.release.wait(10):
                        raise AssertionError("The test did not release its embedding request")
                    if self.fail:
                        return httpx.Response(503, json={"error": {
                            "code": 503, "message": "Offline provider failure", "status": "UNAVAILABLE",
                        }})
            return httpx.Response(200, json={"embeddings": [{"values": [1.0, 0.0, 0.0]}]})

        self.http = httpx.Client(transport=httpx.MockTransport(embed))
        self.async_http = httpx.AsyncClient(transport=httpx.MockTransport(embed))
        self.sdk = genai.Client(api_key="offline-test-key", http_options=types.HttpOptions(
            base_url="https://embedding.invalid", httpx_client=self.http,
            httpx_async_client=self.async_http, retry_options=types.HttpRetryOptions(attempts=1),
        ))
        with patch.dict(os.environ, {"GOOGLE_API_KEY": ""}):
            self.store = MultimodalRagStore(dimensions=3)
        self.store.client = self.sdk
        self.existing = self.store.add_text_source("Existing", "Existing evidence")
        self.store_patch = patch.object(server, "RAG_STORE", self.store)
        self.store_patch.start()
        self.client = TestClient(server.app)
        self.client.__enter__()

    def tearDown(self):
        self.release.set()
        self.client.__exit__(None, None, None)
        self.store_patch.stop()
        asyncio.run(self.sdk.aio.aclose())
        self.sdk.close()
        self.http.close()

    def while_embedding_waits(self, operation, observation):
        with ThreadPoolExecutor(max_workers=2) as pool:
            pending = pool.submit(operation)
            try:
                self.assertTrue(self.entered.wait(5), "The real SDK did not reach its transport")
                observed = pool.submit(observation).result(timeout=2)
                self.assertFalse(pending.done())
            finally:
                self.release.set()
            return pending.result(timeout=5), observed

    def inspect_and_update_existing_state(self):
        space = self.client.get("/space")
        self.assertEqual(space.status_code, 200, space.text)
        self.assertEqual([source["id"] for source in space.json()["sources"]], [self.existing.id])
        health = self.client.get("/health")
        self.assertEqual(health.status_code, 200, health.text)
        self.assertEqual((health.json()["sources"], health.json()["chunks"]), (1, 1))
        deleted = self.client.delete(f"/sources/{self.existing.id}")
        self.assertEqual(deleted.status_code, 200, deleted.text)
        added = self.client.post("/sources/text", json={"title": "Concurrent", "text": "Fresh evidence"})
        self.assertEqual(added.status_code, 200, added.text)
        return added.json()["source"]["id"]

    def test_text_ingestion_publishes_all_chunks_after_other_requests_finish(self):
        self.matches = lambda body: "pending-word" in body
        self.block_after = 2
        response, other_id = self.while_embedding_waits(
            lambda: self.client.post("/sources/text", json={
                "title": "Pending", "text": " ".join(f"pending-word{i}" for i in range(300)),
            }),
            self.inspect_and_update_existing_state,
        )
        self.assertEqual(response.status_code, 200, response.text)
        source = response.json()["source"]
        self.assertEqual(source["chunks"], 3)
        self.assertEqual([item.id for item in self.store.sources], [other_id, source["id"]])
        self.assertEqual(len(self.store.chunks), 4)
        self.assertEqual([chunk.metadata["chunk_index"] for chunk in self.store.chunks
                          if chunk.source_id == source["id"]], [1, 2, 3])

    def test_file_ingestion_keeps_the_existing_index_available(self):
        self.matches = lambda body: '"inline_data"' in body or '"inlineData"' in body
        response, other_id = self.while_embedding_waits(
            lambda: self.client.post("/sources/file", files={
                "file": ("fixture.png", b"offline image fixture", "image/png"),
            }),
            self.inspect_and_update_existing_state,
        )
        self.assertEqual(response.status_code, 200, response.text)
        source = response.json()["source"]
        self.assertEqual(source["modality"], "image")
        self.assertEqual([item.id for item in self.store.sources], [other_id, source["id"]])
        self.assertEqual(len(self.store.chunks), 2)

    def test_query_uses_a_coherent_index_after_concurrent_deletion_and_ingestion(self):
        self.matches = lambda body: "question answering" in body
        with patch.object(server, "_run_adk_agent", new=AsyncMock(return_value="Offline answer")):
            response, other_id = self.while_embedding_waits(
                lambda: self.client.post("/ask", json={"question": "Which evidence is current?"}),
                self.inspect_and_update_existing_state,
            )
        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        self.assertEqual([match["source_id"] for match in payload["matches"]], [other_id])
        self.assertEqual([source["id"] for source in payload["space"]["sources"]], [other_id])
        self.assertEqual(payload["answer"], "Offline answer")

    def test_failed_ingestion_does_not_undo_a_concurrent_success(self):
        self.matches = lambda body: "pending-word" in body
        self.block_after = 2
        self.fail = True
        response, other_id = self.while_embedding_waits(
            lambda: self.client.post("/sources/text", json={
                "title": "Failed", "text": " ".join(f"pending-word{i}" for i in range(300)),
            }),
            self.inspect_and_update_existing_state,
        )
        self.assertEqual(response.status_code, 400, response.text)
        self.assertEqual([source.id for source in self.store.sources], [other_id])
        self.assertEqual([chunk.source_id for chunk in self.store.chunks], [other_id])
        self.assertEqual([event["title"] for event in self.store.events
                          if event["type"] == "source_added"], ["Existing", "Concurrent"])


if __name__ == "__main__":
    unittest.main()
