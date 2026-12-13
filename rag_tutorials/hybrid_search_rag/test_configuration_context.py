"""Exercise both hybrid demos' configuration changes without model/network calls."""

import importlib.util
import io
import os
import types
import unittest
from pathlib import Path
from unittest.mock import MagicMock, Mock, patch


class State(dict):
    __getattr__ = dict.__getitem__
    __setattr__ = dict.__setitem__


class ConfigurationContextTests(unittest.TestCase):
    def targets(self):
        root = Path(__file__).resolve().parents[1]
        return [root / "hybrid_search_rag/main.py", root / "local_hybrid_search_rag/local_main.py"]

    def run_app(self, path, *, save=True, upload=False, fail_config=False,
                fail_ingestion=False, question=None):
        old_config, new_config = object(), object()
        old_history = [("What is the old policy?", "The old policy allows 30 days.")]
        state = State(my_config=old_config, documents_loaded=True,
                      chat_history=old_history.copy(), user_env={"ANTHROPIC_API_KEY": "old-fixture"})
        ui = MagicMock()
        ui.session_state = state
        ui.button.return_value = save
        ui.text_input.side_effect = lambda label, **kwargs: {
            "OpenAI API Key": "openai-fixture",
            "Anthropic API Key": "anthropic-fixture",
            "Cohere API Key": "cohere-fixture",
            "Database URL": "sqlite:///new-corpus.sqlite",
            "LLM Model Path": "fixture/llm.gguf",
            "Embedder Model Path": "fixture/embedder.gguf",
        }[label]
        document = io.BytesIO(b"new corpus document")
        document.name = "new-corpus.pdf"
        ui.file_uploader.return_value = [document] if upload else []
        ui.chat_input.return_value = question
        raglite = types.ModuleType("raglite")
        raglite.RAGLiteConfig = Mock(return_value=new_config)
        if fail_config:
            raglite.RAGLiteConfig.side_effect = ValueError("fixture configuration failure")
        raglite.insert_document = Mock()
        if fail_ingestion:
            raglite.insert_document.side_effect = ValueError("fixture ingestion failure")
        raglite.hybrid_search = Mock(return_value=(["new-chunk"], [0.9]))
        raglite.retrieve_chunks = Mock(return_value=["new evidence"])
        raglite.rerank_chunks = Mock(return_value=["new evidence"])
        raglite.rag = Mock(return_value=iter(["new answer"]))
        rerankers = types.ModuleType("rerankers")
        rerankers.Reranker = Mock()

        cache_spec = importlib.util.spec_from_file_location("upload_cache", path.with_name("upload_cache.py"))
        cache = importlib.util.module_from_spec(cache_spec)
        cache_spec.loader.exec_module(cache)
        modules = {"streamlit": ui, "raglite": raglite, "rerankers": rerankers,
                   "anthropic": types.ModuleType("anthropic"), "upload_cache": cache}
        with patch.dict("sys.modules", modules), patch.dict(os.environ):
            spec = importlib.util.spec_from_file_location("hybrid_configuration_fixture", path)
            app = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(app)
            app.main()
        return state, ui, raglite, old_config, new_config, old_history

    def test_new_configuration_waits_for_its_own_documents(self):
        for path in self.targets():
            with self.subTest(path=path):
                state, ui, model, _, new, _ = self.run_app(path, question="New question")
                self.assertIs(state.my_config, new)
                self.assertFalse(state.documents_loaded)
                self.assertEqual(state.chat_history, [])
                ui.chat_input.assert_not_called()
                model.hybrid_search.assert_not_called()
                model.rag.assert_not_called()

    def test_reuploaded_documents_do_not_receive_old_corpus_history(self):
        for path in self.targets():
            with self.subTest(path=path):
                state, _, model, _, new, _ = self.run_app(path, upload=True, question="New question")
                self.assertTrue(state.documents_loaded)
                self.assertEqual(model.insert_document.call_count, 1)
                self.assertIs(model.insert_document.call_args.kwargs["config"], new)
                model.rag.assert_called_once()
                self.assertEqual(model.rag.call_args.kwargs["messages"], [])
                self.assertIs(model.rag.call_args.kwargs["config"], new)
                self.assertEqual(state.chat_history, [("New question", "new answer")])

    def test_failed_new_ingestion_does_not_reuse_old_readiness(self):
        for path in self.targets():
            with self.subTest(path=path):
                state, ui, model, _, new, _ = self.run_app(
                    path, upload=True, fail_ingestion=True, question="New question")
                self.assertIs(state.my_config, new)
                self.assertFalse(state.documents_loaded)
                self.assertEqual(state.chat_history, [])
                ui.chat_input.assert_not_called()
                model.rag.assert_not_called()

    def test_ordinary_rerun_keeps_the_active_conversation(self):
        for path in self.targets():
            with self.subTest(path=path):
                state, _, model, old, _, history = self.run_app(path, save=False, question="Follow up")
                self.assertIs(state.my_config, old)
                self.assertTrue(state.documents_loaded)
                self.assertEqual(model.rag.call_args.kwargs["messages"], [
                    {"role": "user", "content": history[0][0]},
                    {"role": "assistant", "content": history[0][1]},
                ])
                self.assertEqual(state.chat_history, history + [("Follow up", "new answer")])

    def test_failed_configuration_keeps_the_working_context(self):
        for path in self.targets():
            with self.subTest(path=path):
                state, ui, model, old, _, history = self.run_app(path, fail_config=True)
                self.assertIs(state.my_config, old)
                self.assertTrue(state.documents_loaded)
                self.assertEqual(state.chat_history, history)
                ui.error.assert_called_once()
                model.rag.assert_not_called()


if __name__ == "__main__":
    unittest.main()
