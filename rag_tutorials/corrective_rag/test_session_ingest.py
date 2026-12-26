"""Run the script as Streamlit reruns it, with offline loaders, Qdrant and models."""
import runpy
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from langchain_core.documents import Document
from langchain_core.runnables import RunnableLambda


URL = "https://example.com/paper.pdf"
OTHER_URL = "https://example.com/other.pdf"


class SessionState(dict):
    __getattr__ = dict.__getitem__
    __setattr__ = dict.__setitem__


class Upload:
    def __init__(self, name, content):
        self.name = name
        self.content = content

    def getvalue(self):
        return self.content


class Qdrant:
    """Stands in for the Qdrant server that all sessions share."""

    def __init__(self):
        self.module = MagicMock()
        self.client = self.module.QdrantClient.return_value

    def names(self, method):
        calls = getattr(self.client, method).call_args_list
        return [call.kwargs.get("collection_name") or call.args[0] for call in calls]


class Session:
    """One browser session: its own state, rerun once per interaction."""

    def __init__(self, qdrant):
        self.state = SessionState()
        self.qdrant = qdrant
        self.loaders = MagicMock()
        self.vectorstores = MagicMock()
        for loader in (self.loaders.PyPDFLoader, self.loaders.TextLoader, self.loaders.WebBaseLoader):
            loader.return_value.load.return_value = [Document(page_content="Policy text")]

    def loads(self):
        return sum(loader.return_value.load.call_count for loader in (
            self.loaders.PyPDFLoader, self.loaders.TextLoader, self.loaders.WebBaseLoader))

    def rerun(self, url=URL, upload=None, qdrant_url="offline"):
        st = MagicMock()
        st.session_state = self.state
        st.radio.return_value = "File Upload" if upload else "URL"
        st.file_uploader.return_value = upload
        st.text_input.side_effect = lambda label, **kw: (
            "" if "question" in label else url if "document URL" in label
            else qdrant_url if label == "Qdrant URL" else "offline")
        mocks = {name: MagicMock() for name in (
            "langchain_text_splitters",
            "langchain_openai", "qdrant_client.models", "nest_asyncio", "yaml",
        )}
        mocks["streamlit"] = st
        mocks["qdrant_client"] = self.qdrant.module
        mocks["langchain_community.document_loaders"] = self.loaders
        mocks["langchain_community.vectorstores"] = self.vectorstores
        mocks["langchain"] = SimpleNamespace(hub=None, verbose=False, debug=False, llm_cache=None)
        mocks["langchain_anthropic"] = SimpleNamespace(ChatAnthropic=lambda **kw: RunnableLambda(str))
        with patch.dict(sys.modules, mocks):
            runpy.run_path(str(Path(__file__).with_name("corrective_rag.py")))


class RerunTests(unittest.TestCase):
    def setUp(self):
        self.qdrant = Qdrant()
        self.session = Session(self.qdrant)

    def test_rerun_with_the_same_url_does_not_load_the_document_again(self):
        self.session.rerun()
        self.session.rerun()  # e.g. the user typed a question
        self.assertEqual(self.session.loads(), 1)
        self.assertEqual(len(self.qdrant.names("create_collection")), 1)

    def test_same_upload_under_another_name_is_ingested_once(self):
        self.session.rerun(upload=Upload("policy.txt", b"one"))
        self.session.rerun(upload=Upload("copy.txt", b"one"))
        self.assertEqual(self.session.loads(), 1)
        self.assertEqual(len(self.qdrant.names("create_collection")), 1)

    def test_new_content_under_the_same_name_is_ingested(self):
        self.session.rerun(upload=Upload("policy.txt", b"one"))
        self.session.rerun(upload=Upload("policy.txt", b"two"))
        self.assertEqual(self.session.loads(), 2)
        self.assertEqual(len(self.qdrant.names("create_collection")), 2)


class FailedIngestTests(unittest.TestCase):
    def setUp(self):
        self.qdrant = Qdrant()
        self.session = Session(self.qdrant)
        self.session.rerun()  # the first document is ingested

    def test_going_back_after_a_failed_ingest_ingests_the_first_document_again(self):
        store = self.session.vectorstores.Qdrant.return_value
        store.add_documents.side_effect = RuntimeError("embedding failed")
        with self.assertRaises(RuntimeError):
            self.session.rerun(url=OTHER_URL)  # its collection was already replaced
        self.assertIsNone(self.session.state.retriever)

        store.add_documents.side_effect = None
        self.session.rerun()
        self.assertEqual(self.session.loads(), 3)
        self.assertIsNotNone(self.session.state.retriever)

    def test_document_that_fails_to_load_is_not_answered_from_the_earlier_one(self):
        self.session.loaders.PyPDFLoader.return_value.load.side_effect = RuntimeError("not found")
        self.session.rerun(url=OTHER_URL)
        self.assertIsNone(self.session.state.retriever)

    def test_another_qdrant_url_gets_the_document_too(self):
        self.session.rerun(qdrant_url="http://other-qdrant:6333")
        self.assertEqual(self.session.loads(), 2)
        self.assertEqual(len(self.qdrant.names("create_collection")), 2)


class CollectionTests(unittest.TestCase):
    def test_a_session_never_deletes_or_reads_the_collection_of_another(self):
        qdrant = Qdrant()
        first, second = Session(qdrant), Session(qdrant)
        first.rerun()
        created_by_first = qdrant.names("create_collection")
        second.rerun()
        second.rerun(url="https://example.com/other.pdf")

        created_by_second = qdrant.names("create_collection")[len(created_by_first):]
        self.assertEqual(len(created_by_first), 1)
        self.assertEqual(len(set(created_by_second)), 1)
        self.assertNotIn(created_by_first[0], created_by_second)
        # Deleting happens only to replace the session's own collection.
        self.assertEqual(set(qdrant.names("delete_collection")), set(created_by_first + created_by_second))
        self.assertNotIn("rag-qdrant", qdrant.names("delete_collection") + qdrant.names("create_collection"))


if __name__ == "__main__":
    unittest.main()
