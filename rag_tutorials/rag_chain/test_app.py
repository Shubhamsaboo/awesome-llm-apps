"""Offline tests for the Gemini model ids used by app.py (no API key or network)."""
import importlib.util
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

STUBBED_MODULES = (
    "streamlit",
    "langchain_google_genai",
    "langchain_chroma",
    "langchain_community",
    "langchain_community.document_loaders",
    "langchain_text_splitters",
    "langchain_text_splitters.sentence_transformers",
    "langchain_core",
    "langchain_core.prompts",
    "langchain_core.output_parsers",
    "langchain_core.runnables",
)


def models_used(env):
    """Import app.py with stubbed dependencies, run one query, return the model ids."""
    stubs = {name: MagicMock() for name in STUBBED_MODULES}
    with patch.dict(sys.modules, stubs), patch.dict(os.environ, env, clear=True):
        spec = importlib.util.spec_from_file_location("rag_chain_app", Path(__file__).with_name("app.py"))
        app = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(app)
        app.run_rag_chain("question")
    genai = stubs["langchain_google_genai"]
    return (
        genai.ChatGoogleGenerativeAI.call_args.kwargs["model"],
        genai.GoogleGenerativeAIEmbeddings.call_args.kwargs["model"],
    )


class ModelIdTests(unittest.TestCase):
    def test_default_models_are_current(self):
        self.assertEqual(models_used({}), ("gemini-3.8-flash", "models/gemini-embedding-2"))

    def test_models_can_be_overridden_by_env(self):
        env = {"GEMINI_MODEL": "chat-override", "GEMINI_EMBEDDING_MODEL": "embedding-override"}
        self.assertEqual(models_used(env), ("chat-override", "embedding-override"))


if __name__ == "__main__":
    unittest.main()
