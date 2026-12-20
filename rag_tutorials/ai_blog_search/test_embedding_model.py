"""Offline tests for the Gemini embedding configuration."""

import importlib.util
import json
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from google import genai
from google.genai import types
import httpx
from langchain_core.documents import Document
from qdrant_client import QdrantClient
import streamlit as st


APP_FILE = Path(__file__).with_name("app.py")


def load_app(env_value, module_name):
    env = {} if env_value is None else {"GEMINI_EMBEDDING_MODEL": env_value}
    spec = importlib.util.spec_from_file_location(module_name, APP_FILE)
    module = importlib.util.module_from_spec(spec)
    with (
        patch.dict(os.environ, env, clear=True),
        patch.object(st, "set_page_config"),
        patch.object(st, "header"),
        patch.object(
            st,
            "session_state",
            {"qdrant_host": "", "qdrant_api_key": "", "gemini_api_key": ""},
        ),
    ):
        spec.loader.exec_module(module)
    return module


def mock_genai_client(requests):
    def respond(request):
        body = json.loads(request.content)
        requests.append(body)
        count = len(body.get("requests", [])) or 1
        vectors = [{"values": [1.0] + [0.0] * 767} for _ in range(count)]
        return httpx.Response(200, json={"embeddings": vectors})

    http_client = httpx.Client(transport=httpx.MockTransport(respond))
    return genai.Client(
        api_key="offline-test",
        http_options=types.HttpOptions(httpx_client=http_client),
    )


class EmbeddingModelTests(unittest.TestCase):
    def test_model_default_override_and_empty_fallback(self):
        cases = [
            (None, "gemini-embedding-2"),
            ("models/custom-embedding", "models/custom-embedding"),
            ("", "gemini-embedding-2"),
        ]
        for index, (env_value, expected) in enumerate(cases):
            with self.subTest(env_value=env_value):
                app = load_app(env_value, f"blog_embedding_config_{index}")
                self.assertEqual(app.EMBEDDING_MODEL, expected)
                self.assertEqual(
                    app.COLLECTION_NAME,
                    f"qdrant_db_{expected.rsplit('/', 1)[-1]}",
                )

    def open_app(self):
        """Run the app's own setup with only the HTTP and Qdrant boundaries replaced."""
        app = load_app(None, "blog_embedding_app")
        requests = []
        real_model = app.GeminiEmbeddingModel

        def build_offline(**kwargs):
            embedding = real_model(**kwargs)
            embedding.client = mock_genai_client(requests)
            return embedding

        session = SimpleNamespace(
            qdrant_host="offline",
            qdrant_api_key="offline",
            gemini_api_key="offline-test",
        )
        with (
            patch.object(app.st, "session_state", session),
            patch.object(app.st, "error", side_effect=AssertionError),
            patch.object(app, "GeminiEmbeddingModel", side_effect=build_offline),
            patch.object(app, "QdrantClient", return_value=QdrantClient(":memory:")),
        ):
            embedding, client, store = app.initialize_components()
        requests.clear()  # drop the store's own dimension check
        return app, embedding, client, store, requests

    def test_request_payload(self):
        _, embedding, _, _, requests = self.open_app()

        embedding.embed_documents(["first", "second"])
        embedding.embed_query("question")

        sent = [item for body in requests for item in body["requests"]]
        self.assertEqual(
            [item["content"]["parts"][0]["text"] for item in sent],
            [
                "title: none | text: first",
                "title: none | text: second",
                "task: search result | query: question",
            ],
        )
        for item in sent:
            self.assertEqual(item["model"], "models/gemini-embedding-2")
            self.assertEqual(item["outputDimensionality"], 768)
            self.assertEqual(item["taskType"], "TASK_TYPE_UNSPECIFIED")

    def test_each_chunk_becomes_a_point_in_the_model_collection(self):
        app, _, client, store, requests = self.open_app()

        store.add_documents(
            [Document(page_content=f"chunk {index}") for index in range(3)]
        )

        self.assertEqual(client.count(app.COLLECTION_NAME, exact=True).count, 3)
        collection = client.get_collection(app.COLLECTION_NAME)
        self.assertEqual(collection.config.params.vectors.size, 768)
        self.assertEqual(
            [item["content"]["parts"][0]["text"] for item in requests[0]["requests"]],
            [f"title: none | text: chunk {index}" for index in range(3)],
        )


if __name__ == "__main__":
    unittest.main()
