"""Offline Streamlit coverage for failed vector-store ingestion."""

from pathlib import Path
import sys
import tempfile
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from streamlit.testing.v1 import AppTest


APP = Path(__file__).with_name("qwen_local_rag_agent.py")
URL = "https://example.com/first"


class IngestionRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.fail_next = False
        self.stores = []
        self.uploads = []
        self.agent = Mock()
        self.agent.run.return_value = SimpleNamespace(content="Answer using retained evidence")

        def document():
            return SimpleNamespace(page_content="Previously indexed evidence", metadata={})

        def vector_store(**kwargs):
            store = Mock()

            def add_documents(documents):
                if self.fail_next:
                    self.fail_next = False
                    raise RuntimeError("Vector database temporarily unavailable")

            store.add_documents.side_effect = add_documents
            store.as_retriever.return_value.invoke.return_value = [document()]
            self.stores.append(store)
            return store

        class QdrantClient:
            def __init__(self, **kwargs):
                pass

            def create_collection(self, **kwargs):
                pass

            def collection_exists(self, *args, **kwargs):
                return True

            def count(self, **kwargs):
                return SimpleNamespace(count=1)

            def delete(self, **kwargs):
                pass

        attributes = {
            "agno.agent": {"Agent": Mock(return_value=self.agent)},
            "agno.models.ollama": {"Ollama": Mock()},
            "agno.tools.exa": {"ExaTools": Mock()},
            "agno.knowledge.embedder.ollama": {"OllamaEmbedder": Mock()},
            "langchain_community.document_loaders": {
                "PyPDFLoader": Mock(side_effect=lambda *a, **k: SimpleNamespace(load=lambda: [document()])),
                "WebBaseLoader": Mock(side_effect=lambda *a, **k: SimpleNamespace(load=lambda: [document()])),
            },
            "langchain_text_splitters": {"RecursiveCharacterTextSplitter": Mock(return_value=SimpleNamespace(split_documents=lambda docs: docs))},
            "langchain_qdrant": {"QdrantVectorStore": vector_store},
            "qdrant_client": {"QdrantClient": QdrantClient},
            "qdrant_client.models": {
                "Distance": SimpleNamespace(COSINE="cosine"),
                **{name: Mock() for name in ("FieldCondition", "Filter", "FilterSelector", "MatchValue", "VectorParams")},
            },
            "langchain_core.embeddings": {"Embeddings": object},
        }
        modules = {}
        for name, values in attributes.items():
            module = ModuleType(name)
            module.__dict__.update(values)
            modules[name] = module
        imports = patch.dict(sys.modules, modules)
        imports.start()
        self.addCleanup(imports.stop)

        # AppTest has no upload setter; supply the uploaded-file boundary while
        # keeping the complete app's PDF batching and source-state flow intact.
        uploader = patch("streamlit.file_uploader", side_effect=lambda *a, **k: self.uploads)
        uploader.start()
        self.addCleanup(uploader.stop)
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        named_file = tempfile.NamedTemporaryFile

        def temporary_file(*args, **kwargs):
            kwargs.setdefault("dir", directory.name)
            return named_file(*args, **kwargs)

        staging = patch.object(tempfile, "NamedTemporaryFile", side_effect=temporary_file)
        staging.start()
        self.addCleanup(staging.stop)

    def app(self):
        app = AppTest.from_file(str(APP)).run()
        self.assertEqual(len(app.exception), 0)
        return app

    def test_chat_history_survives_reruns_until_cleared(self):
        app = self.app()
        self.agent.run.side_effect = [
            SimpleNamespace(content="Mercury"),
            SimpleNamespace(content="Venus"),
        ]

        def transcript():
            self.assertEqual(len(app.exception), 0)
            return [(message.name, message.markdown[0].value) for message in app.chat_message]

        app.chat_input[0].set_value("First planet?").run()
        app.sidebar.slider[0].set_value(0.8).run()
        first = [("user", "First planet?"), ("assistant", "Mercury")]
        self.assertEqual(transcript(), first)

        app.chat_input[0].set_value("Second planet?").run()
        self.assertEqual(transcript(), first + [("user", "Second planet?"), ("assistant", "Venus")])
        app.sidebar.button[0].click().run()
        self.assertEqual(transcript(), [])
        self.assertEqual(self.agent.run.call_count, 2)

    def url_input(self, app):
        return next(x for x in app.text_input if x.label == "Enter URL to scrape")

    def test_failed_url_can_be_retried_on_the_next_run(self):
        app = self.app()
        self.fail_next = True
        self.url_input(app).input(URL).run()
        self.assertEqual(len(app.exception), 0)
        self.assertNotIn(URL, app.session_state.processed_documents)
        self.assertIsNone(app.session_state.vector_store)
        app.run()
        self.assertEqual(app.session_state.processed_documents, [URL])
        self.assertIs(app.session_state.vector_store, self.stores[-1])
        self.assertEqual(len(self.stores), 2)

    def test_a_failed_addition_keeps_existing_evidence_searchable(self):
        app = self.app()
        self.url_input(app).input(URL).run()
        previous = app.session_state.vector_store
        self.fail_next = True
        self.url_input(app).input("https://example.com/second").run()
        self.assertIs(app.session_state.vector_store, previous)
        self.assertEqual(app.session_state.processed_documents, [URL])
        self.url_input(app).input("")
        app.chat_input[0].set_value("What was previously indexed?").run()
        self.assertEqual(len(app.exception), 0)
        previous.as_retriever.return_value.invoke.assert_called_once()
        self.assertIn("Previously indexed evidence", self.agent.run.call_args.args[0])

    def test_a_failed_pdf_batch_is_retried_as_a_batch(self):
        app = self.app()
        self.uploads = [
            SimpleNamespace(name="first.pdf", getvalue=lambda: b"first loader fixture"),
            SimpleNamespace(name="second.pdf", getvalue=lambda: b"second loader fixture"),
        ]
        self.fail_next = True
        app.run()
        self.assertEqual(len(app.exception), 0)
        self.assertEqual(app.session_state.processed_documents, [])
        app.run()
        self.assertEqual(app.session_state.processed_documents, ["first.pdf", "second.pdf"])
        self.assertIs(app.session_state.vector_store, self.stores[-1])
        self.assertEqual(len(self.stores), 2)
        self.assertEqual(len(self.stores[-1].add_documents.call_args.args[0]), 2)

    def test_successful_url_is_not_ingested_again(self):
        app = self.app()
        self.url_input(app).input(URL).run()
        previous = app.session_state.vector_store
        app.run()
        self.assertEqual(len(self.stores), 1)
        self.assertEqual(app.session_state.processed_documents, [URL])
        self.assertIs(app.session_state.vector_store, previous)

    def test_duplicate_hash_is_skipped_and_modified_pdf_is_ingested(self):
        app = self.app()
        self.uploads = [
            SimpleNamespace(name="report.pdf", getvalue=lambda: b"version 1"),
        ]
        app.run()
        self.assertEqual(len(self.stores), 1)
        self.assertEqual(len(app.session_state.processed_file_hashes), 1)
        self.assertEqual(app.session_state.processed_documents, ["report.pdf"])

        # Same bytes under another filename hit the hash set and skip ingestion.
        self.uploads = [
            SimpleNamespace(name="report_copy.pdf", getvalue=lambda: b"version 1"),
        ]
        app.run()
        self.assertEqual(len(self.stores), 1)
        self.assertEqual(len(app.session_state.processed_file_hashes), 1)

        # Updated bytes under the same filename have a new hash and get ingested.
        self.uploads = [
            SimpleNamespace(name="report.pdf", getvalue=lambda: b"version 2"),
        ]
        app.run()
        self.assertEqual(len(self.stores), 2)
        self.assertEqual(len(app.session_state.processed_file_hashes), 2)
        self.assertEqual(app.session_state.processed_documents, ["report.pdf"])

    def test_failed_ingestion_does_not_record_hash_before_retry(self):
        app = self.app()
        self.uploads = [
            SimpleNamespace(name="report.pdf", getvalue=lambda: b"version 1"),
        ]
        self.fail_next = True
        app.run()
        self.assertEqual(app.session_state.processed_file_hashes, set())
        self.assertEqual(app.session_state.processed_documents, [])

        app.run()
        self.assertEqual(len(self.stores), 2)
        self.assertEqual(len(app.session_state.processed_file_hashes), 1)
        self.assertEqual(app.session_state.processed_documents, ["report.pdf"])


if __name__ == "__main__":
    unittest.main()
