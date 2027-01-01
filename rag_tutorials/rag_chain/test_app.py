"""Offline tests for the Gemini model ids used by app.py (no API key or network)."""
import importlib.util
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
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
        self.assertEqual(models_used({}), ("gemini-4-neon", "models/gemini-embedding-2"))

    def test_models_can_be_overridden_by_env(self):
        env = {"GEMINI_MODEL": "chat-override", "GEMINI_EMBEDDING_MODEL": "embedding-override"}
        self.assertEqual(models_used(env), ("chat-override", "embedding-override"))


class AddToDbTests(unittest.TestCase):
    def _load_app(self):
        stubs = {name: MagicMock() for name in STUBBED_MODULES}
        with patch.dict(sys.modules, stubs):
            spec = importlib.util.spec_from_file_location("rag_chain_app", Path(__file__).with_name("app.py"))
            app = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(app)
        return app, stubs

    def test_add_to_db_skips_empty_chunks(self):
        app, _ = self._load_app()
        app.PyPDFLoader.return_value.load.return_value = []
        uploaded = SimpleNamespace(name="empty.pdf", getbuffer=lambda: b"%PDF-1.4")

        with tempfile.TemporaryDirectory() as tmpdir:
            prev_cwd = os.getcwd()
            os.chdir(tmpdir)
            try:
                app.add_to_db([uploaded])
                app.db.add_documents.assert_not_called()
                self.assertFalse(Path(tmpdir, "temp", "empty.pdf").exists())
            finally:
                os.chdir(prev_cwd)

    def test_add_to_db_cleans_temp_file_on_loader_error(self):
        app, _ = self._load_app()
        app.PyPDFLoader.return_value.load.side_effect = RuntimeError("corrupt pdf")
        uploaded = SimpleNamespace(name="broken.pdf", getbuffer=lambda: b"bad")

        with tempfile.TemporaryDirectory() as tmpdir:
            prev_cwd = os.getcwd()
            os.chdir(tmpdir)
            try:
                with self.assertRaises(RuntimeError):
                    app.add_to_db([uploaded])
                self.assertFalse(Path(tmpdir, "temp", "broken.pdf").exists())
            finally:
                os.chdir(prev_cwd)

    def test_add_to_db_sanitizes_uploaded_filename(self):
        app, stubs = self._load_app()
        app.PyPDFLoader.return_value.load.return_value = [SimpleNamespace(page_content="hello", metadata={"page": 0})]
        splitter = stubs["langchain_text_splitters.sentence_transformers"].SentenceTransformersTokenTextSplitter
        splitter.return_value.create_documents.return_value = ["chunk"]
        uploaded = SimpleNamespace(name="../../escaped.pdf", getbuffer=lambda: b"%PDF-1.4")

        with tempfile.TemporaryDirectory() as tmpdir:
            work_dir = Path(tmpdir, "app")
            work_dir.mkdir()
            prev_cwd = os.getcwd()
            os.chdir(work_dir)
            try:
                app.add_to_db([uploaded])
                loaded_path = app.PyPDFLoader.call_args.args[0]
                self.assertEqual(Path(loaded_path), Path("./temp/escaped.pdf"))
                self.assertFalse(Path(tmpdir, "escaped.pdf").exists())
                app.db.add_documents.assert_called_once_with(["chunk"])
            finally:
                os.chdir(prev_cwd)


if __name__ == "__main__":
    unittest.main()
