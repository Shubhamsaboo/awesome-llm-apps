"""Changing a credential must rebuild the cached retriever with the new one.

The app script runs for real on each simulated Streamlit rerun; only the UI and
the network clients (Qdrant, OpenAI embeddings, loaders, Anthropic) are offline.
"""
import runpy
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from langchain_core.runnables import RunnableLambda

SCRIPT = str(Path(__file__).with_name("corrective_rag.py"))


class State(dict):
    """Streamlit session state: survives reruns, readable as items or attributes."""
    __setattr__ = dict.__setitem__

    def __getattr__(self, name):
        try:
            return self[name]
        except KeyError:
            raise AttributeError(name) from None


class CredentialChangeTests(unittest.TestCase):
    def setUp(self):
        self.state = State()
        self.inputs = {
            "Anthropic API Key": "anthropic-key", "OpenAI API Key": "openai-key-1",
            "Tavily API Key": "", "Qdrant URL": "https://cluster-1.example",
            "Qdrant API Key": "qdrant-key-1", "Document URL": "https://docs.example/a",
            "Enter document URL:": "https://docs.example/a",
            "Please enter your question:": "",
        }
        self.method = "URL"
        self.upload = None
        self.clients = []      # every Qdrant client the app opens
        self.embedders = []    # every embedding client the app creates
        self.stores = []       # every vector store, with the clients it was built from

    def rerun(self):
        """One Streamlit rerun of the whole script against the same session."""
        st = MagicMock()
        st.session_state = self.state
        st.sidebar.__enter__.return_value = st.sidebar
        st.radio.side_effect = lambda *a, **kw: self.method
        st.text_input.side_effect = lambda label, **kw: self.inputs[label]
        st.file_uploader.side_effect = lambda *a, **kw: self.upload
        st.stop.side_effect = AssertionError("the app stopped")

        def qdrant_client(**kwargs):
            self.clients.append(kwargs)
            return SimpleNamespace(create_collection=MagicMock(), credentials=kwargs)

        def embeddings(**kwargs):
            self.embedders.append(kwargs)
            return SimpleNamespace(credentials=kwargs)

        def vector_store(*, client, collection_name, embeddings):
            store = MagicMock()
            store.qdrant, store.embeddings, store.collection = (
                client.credentials, embeddings.credentials, collection_name)
            store.as_retriever.return_value = SimpleNamespace(store=store)
            self.stores.append(store)
            return store

        mocks = {name: MagicMock() for name in (
            "langchain_text_splitters", "langchain_community.document_loaders",
            "nest_asyncio", "yaml",
        )}
        mocks["streamlit"] = st
        mocks["qdrant_client"] = SimpleNamespace(QdrantClient=qdrant_client)
        mocks["qdrant_client.models"] = MagicMock()
        mocks["langchain_openai"] = SimpleNamespace(OpenAIEmbeddings=embeddings, ChatOpenAI=MagicMock())
        mocks["langchain_community.vectorstores"] = SimpleNamespace(Qdrant=vector_store)
        mocks["langchain"] = SimpleNamespace(hub=None, verbose=False, debug=False, llm_cache=None)
        mocks["langchain_anthropic"] = SimpleNamespace(
            ChatAnthropic=lambda **kw: RunnableLambda(lambda prompt: "answer"))
        # Unlike patch.dict, keep the real libraries the script imports (langgraph,
        # langsmith) loaded between reruns; they cannot be imported twice.
        replaced = {name: sys.modules.get(name) for name in mocks}
        sys.modules.update(mocks)
        try:
            return runpy.run_path(SCRIPT)
        finally:
            for name, module in replaced.items():
                if module is None:
                    sys.modules.pop(name, None)
                else:
                    sys.modules[name] = module

    def active(self):
        """The credentials behind the retriever the app would answer with."""
        retriever = self.rerun()["retriever"]
        self.assertIs(retriever, self.state.retriever)
        return retriever.store

    def test_unchanged_inputs_reuse_the_retriever_across_reruns(self):
        first = self.active()
        self.assertIs(self.active(), first)
        self.assertIs(self.active(), first)
        self.assertEqual(len(self.stores), 1)
        first.add_documents.assert_called_once()

    def test_changed_qdrant_key_rebuilds_the_retriever_with_the_new_key(self):
        first = self.active()
        self.assertEqual(first.qdrant["api_key"], "qdrant-key-1")
        self.inputs["Qdrant API Key"] = "qdrant-key-2"
        second = self.active()
        self.assertIsNot(second, first)
        self.assertEqual(second.qdrant, {"url": "https://cluster-1.example", "api_key": "qdrant-key-2"})
        self.assertNotEqual(second.collection, first.collection)
        second.add_documents.assert_called_once()
        self.assertIs(self.active(), second)

    def test_changed_openai_key_rebuilds_the_retriever_with_new_embeddings(self):
        first = self.active()
        self.assertEqual(first.embeddings["api_key"], "openai-key-1")
        self.inputs["OpenAI API Key"] = "openai-key-2"
        second = self.active()
        self.assertIsNot(second, first)
        self.assertEqual(second.embeddings["api_key"], "openai-key-2")
        self.assertEqual(second.qdrant["api_key"], "qdrant-key-1")

    def test_changed_qdrant_url_rebuilds_the_retriever(self):
        first = self.active()
        self.inputs["Qdrant URL"] = "https://cluster-2.example"
        second = self.active()
        self.assertIsNot(second, first)
        self.assertEqual(second.qdrant["url"], "https://cluster-2.example")

    def test_removed_or_restored_key_never_reuses_another_keys_retriever(self):
        first = self.active()
        self.inputs["Qdrant API Key"] = ""          # switch to an unauthenticated cluster
        second = self.active()
        self.assertEqual(second.qdrant["api_key"], "")
        self.inputs["Qdrant API Key"] = "qdrant-key-1"
        third = self.active()
        self.assertEqual(len({id(first), id(second), id(third)}), 3)
        self.assertEqual(third.qdrant["api_key"], "qdrant-key-1")

    def test_moving_text_between_the_two_keys_counts_as_a_change(self):
        self.inputs.update({"Qdrant API Key": "ab", "OpenAI API Key": "c"})
        first = self.active()
        self.inputs.update({"Qdrant API Key": "a", "OpenAI API Key": "bc"})
        second = self.active()
        self.assertIsNot(second, first)
        self.assertEqual((second.qdrant["api_key"], second.embeddings["api_key"]), ("a", "bc"))

    def test_changes_to_unrelated_keys_keep_the_retriever(self):
        first = self.active()
        self.inputs["Tavily API Key"] = "tavily-key"
        self.inputs["Anthropic API Key"] = "anthropic-key-2"
        self.assertIs(self.active(), first)

    def test_failed_reingestion_leaves_no_retriever_from_the_old_key(self):
        self.active()
        self.inputs["Qdrant API Key"] = "rejected-key"
        with patch.object(self, "stores", MagicMock(append=MagicMock(
                side_effect=PermissionError("forbidden")))):
            with self.assertRaises(PermissionError):
                self.rerun()
        self.assertIsNone(self.state.retriever)
        self.assertIsNone(self.state.ingested_source)

    def test_session_state_holds_only_a_fingerprint_of_the_keys(self):
        self.active()
        identity = self.state.ingested_source
        self.assertNotIn("qdrant-key-1", identity)
        self.assertNotIn("openai-key-1", identity)
        self.assertRegex(identity[-1], "^[0-9a-f]{64}$")

    def test_uploaded_file_source_follows_the_same_rule(self):
        self.method = "File Upload"
        self.upload = SimpleNamespace(name="notes.txt", getvalue=lambda: b"Policy text")
        first = self.active()
        self.assertIs(self.active(), first)
        self.inputs["Qdrant API Key"] = "qdrant-key-2"
        second = self.active()
        self.assertIsNot(second, first)
        self.assertEqual(second.qdrant["api_key"], "qdrant-key-2")


if __name__ == "__main__":
    unittest.main()
