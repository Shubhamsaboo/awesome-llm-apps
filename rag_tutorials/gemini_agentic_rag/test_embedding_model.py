"""Offline tests for the Gemini embedding configuration."""

from contextlib import nullcontext
from io import BytesIO
import importlib.util
import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch

from agno.agent import Agent
from google import genai
from google.genai import types
import httpx
from langchain_core.documents import Document
from pypdf import PdfWriter
from qdrant_client import QdrantClient
import streamlit as st


APP_FILE = Path(__file__).with_name("agentic_rag_gemini.py")


class SessionState(dict):
    def __getattr__(self, name):
        try:
            return self[name]
        except KeyError:
            raise AttributeError(name) from None

    def __setattr__(self, name, value):
        self[name] = value


class Sidebar:
    def header(self, *args, **kwargs):
        return None

    def text_input(self, *args, **kwargs):
        return kwargs.get("value", "")

    def button(self, *args, **kwargs):
        return False

    def checkbox(self, *args, **kwargs):
        return False

    def slider(self, *args, **kwargs):
        return kwargs.get("value", 0.0)


def load_app(env_value, module_name):
    env = {} if env_value is None else {"GEMINI_EMBEDDING_MODEL": env_value}
    spec = importlib.util.spec_from_file_location(module_name, APP_FILE)
    module = importlib.util.module_from_spec(spec)
    with (
        patch.dict(os.environ, env, clear=True),
        patch.object(st, "session_state", SessionState()),
        patch.object(st, "sidebar", Sidebar()),
        patch.object(st, "title"),
        patch.object(st, "warning"),
    ):
        spec.loader.exec_module(module)
    return module


def mock_genai_client(requests):
    def respond(request):
        body = json.loads(request.content)
        requests.append(body)
        return httpx.Response(
            200,
            json={"embeddings": [{"values": [1.0] + [0.0] * 767}]},
        )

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
                app = load_app(env_value, f"agentic_embedding_config_{index}")
                self.assertEqual(app.EMBEDDING_MODEL, expected)
                self.assertEqual(
                    app.COLLECTION_NAME,
                    f"gemini-thinking-agent-agno-{expected.rsplit('/', 1)[-1]}",
                )

    def test_request_payload_prefixes_dimension_model_and_no_task_type(self):
        app = load_app(None, "agentic_embedding_payload")
        requests = []
        session = SessionState(google_api_key="offline-test")
        with patch.object(app.st, "session_state", session):
            embedding = app.GeminiEmbedder()
        embedding.client = mock_genai_client(requests)

        embedding.embed_documents(["first", "second"])
        embedding.embed_query("question")

        self.assertEqual(len(requests), 3)
        texts = [body["requests"][0]["content"]["parts"][0]["text"] for body in requests]
        self.assertEqual(
            texts,
            [
                "title: none | text: first",
                "title: none | text: second",
                "task: search result | query: question",
            ],
        )
        for body in requests:
            item = body["requests"][0]
            self.assertEqual(item["model"], "models/gemini-embedding-2")
            self.assertEqual(item["outputDimensionality"], 768)
            self.assertNotIn("taskType", item)

    def test_chunks_create_individual_points_in_model_collection(self):
        app = load_app(None, "agentic_embedding_qdrant")
        requests = []
        session = SessionState(google_api_key="offline-test")
        with patch.object(app.st, "session_state", session):
            embedding = app.GeminiEmbedder()
        embedding.client = mock_genai_client(requests)
        client = QdrantClient(":memory:")
        documents = [Document(page_content=f"chunk {index}") for index in range(3)]

        with (
            patch.object(app, "GeminiEmbedder", return_value=embedding),
            patch.object(app.st, "spinner", return_value=nullcontext()),
            patch.object(app.st, "success"),
            patch.object(app.st, "error"),
        ):
            vector_store = app.create_vector_store(client, documents)

        self.assertIsNotNone(vector_store)
        self.assertEqual(client.count(app.COLLECTION_NAME, exact=True).count, 3)
        collection = client.get_collection(app.COLLECTION_NAME)
        self.assertEqual(collection.config.params.vectors.size, 768)
        sent_texts = [
            body["requests"][0]["content"]["parts"][0]["text"]
            for body in requests
        ]
        self.assertEqual(
            [text for text in sent_texts if "chunk " in text],
            [f"title: none | text: chunk {index}" for index in range(3)],
        )

    def test_small_pdf_upload_is_read(self):
        app = load_app(None, "agentic_pdf")
        upload = BytesIO()
        upload.name = "small.pdf"
        writer = PdfWriter()
        writer.add_blank_page(width=72, height=72)
        writer.write(upload)

        with (
            patch.object(app.st, "error", side_effect=AssertionError),
            patch.object(app, "RecursiveCharacterTextSplitter") as splitter,
        ):
            app.process_pdf(upload)

        pages = splitter.return_value.split_documents.call_args.args[0]
        self.assertEqual([page.metadata["file_name"] for page in pages], ["small.pdf"])

    def test_all_agents_construct_with_installed_agno(self):
        app = load_app(None, "agentic_agents")
        app.search_domains = []
        session = SessionState(exa_api_key="offline-test")
        with patch.object(app.st, "session_state", session):
            agents = [
                app.get_query_rewriter_agent(),
                app.get_web_search_agent(),
                app.get_rag_agent(),
            ]

        self.assertTrue(all(isinstance(agent, Agent) for agent in agents))


if __name__ == "__main__":
    unittest.main()
