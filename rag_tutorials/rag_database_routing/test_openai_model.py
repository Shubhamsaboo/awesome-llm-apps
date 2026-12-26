"""Offline regression tests for env-configurable OpenAI model selection."""

import os
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import rag_database_routing as app

APP_FILE = Path(__file__).with_name("rag_database_routing.py")


class OpenAIModelConfigTests(unittest.TestCase):
    def test_no_retired_gpt4o_reference_in_app(self):
        source = APP_FILE.read_text(encoding="utf-8")
        self.assertNotIn("gpt-4o", source)

    def test_get_openai_model_id_uses_default_when_unset_or_blank(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(app.get_openai_model_id(), app.DEFAULT_OPENAI_MODEL)
        with patch.dict(os.environ, {"OPENAI_MODEL": "   "}, clear=True):
            self.assertEqual(app.get_openai_model_id(), app.DEFAULT_OPENAI_MODEL)

    def test_get_openai_model_id_respects_env_override(self):
        with patch.dict(os.environ, {"OPENAI_MODEL": "gpt-5-mini"}, clear=True):
            self.assertEqual(app.get_openai_model_id(), "gpt-5-mini")

    def test_create_routing_agent_uses_configured_model(self):
        state = SimpleNamespace(openai_api_key="test-key")
        with (
            patch.dict(os.environ, {"OPENAI_MODEL": "gpt-5-mini"}, clear=True),
            patch.object(app.st, "session_state", state),
            patch.object(app, "OpenAIChat") as mock_openai_chat,
            patch.object(app, "Agent") as mock_agent,
        ):
            app.create_routing_agent()

        mock_openai_chat.assert_called_once_with(id="gpt-5-mini", api_key="test-key")
        mock_agent.assert_called_once()

    def test_initialize_models_uses_configured_model(self):
        state = SimpleNamespace(
            openai_api_key="test-key",
            qdrant_url="https://example.qdrant.tech",
            qdrant_api_key="qdrant-key",
            embeddings=None,
            llm=None,
            databases={},
        )
        mock_qdrant_client = MagicMock()
        with (
            patch.dict(os.environ, {"OPENAI_MODEL": "gpt-5-mini"}, clear=True),
            patch.object(app.st, "session_state", state),
            patch.object(app, "OpenAIEmbeddings"),
            patch.object(app, "ChatOpenAI") as mock_chat_openai,
            patch.object(app, "QdrantClient", return_value=mock_qdrant_client),
            patch.object(app, "Qdrant"),
        ):
            ok = app.initialize_models()

        self.assertTrue(ok)
        mock_chat_openai.assert_called_once_with(model="gpt-5-mini", temperature=0)


if __name__ == "__main__":
    unittest.main()
