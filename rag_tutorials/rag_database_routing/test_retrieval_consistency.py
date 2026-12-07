"""Offline checks: python -m unittest test_retrieval_consistency."""

import unittest
from types import SimpleNamespace
from unittest.mock import patch

from langchain_core.documents import Document
from langchain_core.language_models.fake import FakeListLLM
from langchain_core.retrievers import BaseRetriever

import rag_database_routing as app


class ChangingRetriever(BaseRetriever):
    calls: int = 0
    empty: bool = False

    def _get_relevant_documents(self, query, *, run_manager):
        self.calls += 1
        if self.empty:
            return []
        return [Document(page_content=f"Evidence snapshot {self.calls}")]


class EchoPromptLLM(FakeListLLM):
    def _call(self, prompt, stop=None, run_manager=None, **kwargs):
        return prompt


class RetrievalConsistencyTests(unittest.TestCase):
    def test_answer_and_returned_documents_share_one_retrieval(self):
        retriever = ChangingRetriever()
        db = SimpleNamespace(as_retriever=lambda **kwargs: retriever)
        state = SimpleNamespace(llm=EchoPromptLLM(responses=[]))
        with patch.object(app.st, "session_state", state):
            answer, documents = app.query_database(db, "What changed?")
        self.assertEqual(retriever.calls, 1)
        self.assertEqual([document.page_content for document in documents], ["Evidence snapshot 1"])
        self.assertIn("Evidence snapshot 1", answer)
        self.assertNotIn("Evidence snapshot 2", answer)

    def test_empty_retrieval_does_not_invoke_the_model(self):
        retriever = ChangingRetriever(empty=True)
        db = SimpleNamespace(as_retriever=lambda **kwargs: retriever)
        with (
            patch.object(app.st, "session_state", SimpleNamespace(llm=None)),
            patch.object(app.st, "error"),
            patch.object(app, "create_stuff_documents_chain") as create_chain,
        ):
            answer, documents = app.query_database(db, "Missing evidence")
        self.assertEqual(retriever.calls, 1)
        self.assertEqual(documents, [])
        self.assertIn("error", answer)
        create_chain.assert_not_called()


if __name__ == "__main__":
    unittest.main()
