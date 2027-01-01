"""Exercise local hybrid configuration changes without model/network calls."""

import importlib.util
import io
import types
import unittest
from pathlib import Path
from unittest.mock import MagicMock, Mock, patch


class State(dict):
    __getattr__ = dict.__getitem__
    __setattr__ = dict.__setitem__


class ConfigurationContextTests(unittest.TestCase):
    def run_app(self, *, save=True, upload=False, fail_config=False,
                fail_ingestion=False, question=None, fail_at=None, no_matches=False):
        path = Path(__file__).with_name("local_main.py")
        old_config, new_config = object(), object()
        old_history = [("What is the old policy?", "The old policy allows 30 days.")]
        state = State(my_config=old_config, documents_loaded=True,
                      chat_history=old_history.copy())
        ui = MagicMock()
        ui.session_state = state
        ui.button.return_value = save
        ui.text_input.side_effect = lambda label, **kwargs: {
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
        hits = (["first", "second"], [0.9, 0.8])
        raglite.hybrid_search = Mock(return_value=([], []) if no_matches else hits)
        chunks = [object(), object()]
        raglite.retrieve_chunks = Mock(return_value=chunks)
        raglite.rerank_chunks = Mock(return_value=chunks[::-1])
        if fail_at:
            getattr(raglite, fail_at).side_effect = RuntimeError("fixture search failure")
        raglite.rag = Mock(return_value=iter(["new answer"]))
        rerankers = types.ModuleType("rerankers")
        rerankers.Reranker = Mock()

        cache_spec = importlib.util.spec_from_file_location("upload_cache", Path(__file__).with_name("upload_cache.py"))
        cache = importlib.util.module_from_spec(cache_spec)
        cache_spec.loader.exec_module(cache)
        modules = {"streamlit": ui, "raglite": raglite, "rerankers": rerankers,
                   "upload_cache": cache}
        with patch.dict("sys.modules", modules):
            spec = importlib.util.spec_from_file_location("hybrid_configuration_fixture", path)
            app = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(app)
            app.main()
        return state, ui, raglite, old_config, new_config, old_history

    def test_new_configuration_waits_for_its_own_documents(self):
        state, ui, model, _, new, _ = self.run_app(question="New question")
        self.assertIs(state.my_config, new)
        self.assertFalse(state.documents_loaded)
        self.assertEqual(state.chat_history, [])
        ui.chat_input.assert_not_called()
        model.hybrid_search.assert_not_called()
        model.rag.assert_not_called()

    def test_reuploaded_documents_do_not_receive_old_corpus_history(self):
        state, _, model, _, new, _ = self.run_app(upload=True, question="New question")
        self.assertTrue(state.documents_loaded)
        self.assertEqual(model.insert_document.call_count, 1)
        self.assertIs(model.insert_document.call_args.kwargs["config"], new)
        model.rag.assert_called_once()
        self.assertEqual(model.rag.call_args.kwargs["messages"], [])
        self.assertIs(model.rag.call_args.kwargs["config"], new)
        self.assertEqual(state.chat_history, [("New question", "new answer")])

    def test_failed_new_ingestion_does_not_reuse_old_readiness(self):
        state, ui, model, _, new, _ = self.run_app(
            upload=True, fail_ingestion=True, question="New question")
        self.assertIs(state.my_config, new)
        self.assertFalse(state.documents_loaded)
        self.assertEqual(state.chat_history, [])
        ui.chat_input.assert_not_called()
        model.rag.assert_not_called()

    def test_ordinary_rerun_keeps_the_active_conversation(self):
        state, _, model, old, _, history = self.run_app(save=False, question="Follow up")
        self.assertIs(state.my_config, old)
        self.assertTrue(state.documents_loaded)
        self.assertEqual(model.rag.call_args.kwargs["messages"], [
            {"role": "user", "content": history[0][0]},
            {"role": "assistant", "content": history[0][1]},
        ])
        self.assertEqual(state.chat_history, history + [("Follow up", "new answer")])

    def test_document_answer_reuses_the_reranked_chunks(self):
        _, _, model, config, _, _ = self.run_app(save=False, question="Follow up")
        answer = model.rag.call_args.kwargs
        self.assertEqual(answer["search"], model.rerank_chunks.return_value)
        self.assertEqual(answer["max_contexts"], 5)
        model.hybrid_search.assert_called_once_with("Follow up", num_results=20, config=config)
        model.rerank_chunks.assert_called_once_with(
            "Follow up", model.retrieve_chunks.return_value, config=config)

    def test_search_failure_does_not_add_a_general_answer_to_history(self):
        for stage in ("hybrid_search", "retrieve_chunks", "rerank_chunks"):
            with self.subTest(stage=stage):
                state, ui, model, _, _, history = self.run_app(
                    save=False, question="Follow up", fail_at=stage)
                model.rag.assert_not_called()
                ui.error.assert_called_once()
                self.assertEqual(state.chat_history, history)

    def test_no_matches_still_uses_general_knowledge(self):
        state, ui, model, _, _, history = self.run_app(
            save=False, question="Follow up", no_matches=True)
        ui.error.assert_not_called()
        ui.info.assert_called_once_with("Answering from general knowledge.")
        model.rag.assert_called_once()
        self.assertEqual(model.rag.call_args.kwargs["search"], [])
        self.assertEqual(state.chat_history, history + [("Follow up", "new answer")])

    def test_failed_configuration_keeps_the_working_context(self):
        state, ui, model, old, _, history = self.run_app(fail_config=True)
        self.assertIs(state.my_config, old)
        self.assertTrue(state.documents_loaded)
        self.assertEqual(state.chat_history, history)
        ui.error.assert_called_once()
        model.rag.assert_not_called()


if __name__ == "__main__":
    unittest.main()
