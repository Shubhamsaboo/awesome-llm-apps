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
        splitter.return_value.create_documents.return_value = [SimpleNamespace(page_content="chunk")]
        uploaded = SimpleNamespace(name="../../escaped.pdf", getbuffer=lambda: b"%PDF-1.4")

        with tempfile.TemporaryDirectory() as tmpdir:
            work_dir = Path(tmpdir, "app")
            work_dir.mkdir()
            prev_cwd = os.getcwd()
            os.chdir(work_dir)
            try:
                app.add_to_db([uploaded])
                loaded_path = Path(app.PyPDFLoader.call_args.args[0])
                self.assertEqual(loaded_path.parent.resolve(), (work_dir / "temp").resolve())
                self.assertTrue(loaded_path.name.startswith("escaped_"))
                self.assertTrue(loaded_path.name.endswith(".pdf"))
                self.assertFalse(Path(tmpdir, "escaped.pdf").exists())
                self.assertFalse(loaded_path.exists())
                self.assertEqual(len(app.db.add_documents.call_args.args[0]), 1)
            finally:
                os.chdir(prev_cwd)

    def test_add_to_db_filters_whitespace_only_chunks(self):
        app, stubs = self._load_app()
        app.PyPDFLoader.return_value.load.return_value = [SimpleNamespace(page_content="   \n\t ", metadata={"page": 0})]
        splitter = stubs["langchain_text_splitters.sentence_transformers"].SentenceTransformersTokenTextSplitter
        splitter.return_value.create_documents.return_value = [
            SimpleNamespace(page_content="   \n\t "),
            SimpleNamespace(page_content=""),
        ]
        uploaded = SimpleNamespace(name="blank.pdf", getbuffer=lambda: b"%PDF-1.4")

        with tempfile.TemporaryDirectory() as tmpdir:
            prev_cwd = os.getcwd()
            os.chdir(tmpdir)
            try:
                app.add_to_db([uploaded])
                app.db.add_documents.assert_not_called()
            finally:
                os.chdir(prev_cwd)

    def test_add_to_db_preserves_preexisting_file_on_failed_open(self):
        app, _ = self._load_app()
        uploaded = SimpleNamespace(name="report.pdf", getbuffer=lambda: b"%PDF-1.4")

        with tempfile.TemporaryDirectory() as tmpdir:
            prev_cwd = os.getcwd()
            os.chdir(tmpdir)
            try:
                existing = Path("temp", "report.pdf")
                existing.parent.mkdir(parents=True, exist_ok=True)
                existing.write_bytes(b"existing-data")
                with patch("tempfile.NamedTemporaryFile", side_effect=PermissionError("denied")):
                    with self.assertRaises(PermissionError):
                        app.add_to_db([uploaded])
                self.assertTrue(existing.exists())
                self.assertEqual(existing.read_bytes(), b"existing-data")
            finally:
                os.chdir(prev_cwd)

    def test_add_to_db_uses_unique_temp_files_for_same_basename(self):
        app, stubs = self._load_app()
        seen_paths = []

        def fake_loader(path):
            seen_paths.append(path)
            return SimpleNamespace(load=lambda: [SimpleNamespace(page_content="ok", metadata={"page": 0})])

        app.PyPDFLoader.side_effect = fake_loader
        splitter = stubs["langchain_text_splitters.sentence_transformers"].SentenceTransformersTokenTextSplitter
        splitter.return_value.create_documents.return_value = [SimpleNamespace(page_content="ok")]
        first = SimpleNamespace(name="x/report.pdf", getbuffer=lambda: b"first")
        second = SimpleNamespace(name="y/report.pdf", getbuffer=lambda: b"second")

        with tempfile.TemporaryDirectory() as tmpdir:
            prev_cwd = os.getcwd()
            os.chdir(tmpdir)
            try:
                app.add_to_db([first, second])
                self.assertEqual(len(seen_paths), 2)
                self.assertNotEqual(seen_paths[0], seen_paths[1])
            finally:
                os.chdir(prev_cwd)


if __name__ == "__main__":
    unittest.main()
