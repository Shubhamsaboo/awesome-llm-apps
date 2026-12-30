"""Run the compiled graph with offline retrieval, model and HTTP boundaries."""
import json
import runpy
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from langchain_core.documents import Document
from langchain_core.runnables import RunnableLambda


QUESTION = "Explain the policy to a child in one sentence."
REWRITE = "policy details"
LOCAL = Document(page_content="Local policy")
IRRELEVANT = Document(page_content="Unrelated topic")


class WebFallbackTests(unittest.TestCase):
    def setUp(self):
        self.answers = []
        self.rewrites = []
        self.rewrite = REWRITE
        self.retriever = MagicMock()
        self.retriever.get_relevant_documents.return_value = []
        st = MagicMock()
        st.session_state.get.side_effect = {"retriever": self.retriever}.get
        st.session_state.retriever = self.retriever
        st.radio.return_value = "URL"
        st.text_input.side_effect = lambda label, **kw: "offline" if "Key" in label else ""
        self.ui = st

        # The script initializes Streamlit and ingestion clients at import time.
        mocks = {name: MagicMock() for name in (
            "langchain_text_splitters", "langchain_community.document_loaders",
            "langchain_community.vectorstores",
            "langchain_openai", "qdrant_client", "qdrant_client.models", "nest_asyncio", "yaml",
        )}
        mocks["streamlit"] = st
        mocks["langchain"] = SimpleNamespace(hub=None, verbose=False, debug=False, llm_cache=None)
        mocks["langchain_anthropic"] = SimpleNamespace(ChatAnthropic=lambda **kw: RunnableLambda(self.model))
        http = patch("requests.post")
        self.post = http.start()
        self.addCleanup(http.stop)
        self.post.return_value.status_code = 200
        self.post.return_value.json.return_value = {"results": [{"content": "Web policy"}]}
        with patch.dict(sys.modules, mocks):
            self.app = runpy.run_path(str(Path(__file__).with_name("corrective_rag.py")))["app"]

    def model(self, prompt):
        text = prompt.to_string()
        if "grading the relevance" in text:
            return json.dumps({"score": "no" if IRRELEVANT.page_content in text else "yes"})
        if "search-optimized" in text:
            self.rewrites.append(text)
            if self.rewrite is None:
                raise TimeoutError()
            return self.rewrite
        self.answers.append(text)
        return "Grounded answer"

    def ask(self, *docs):
        self.retriever.get_relevant_documents.return_value = list(docs)
        return self.app.invoke({"keys": {"question": QUESTION}})["keys"]

    def test_empty_retrieval_searches_and_answers_original_question(self):
        result = self.ask()
        self.post.assert_called_once()
        payload = json.loads(self.post.call_args.kwargs["data"])
        self.assertEqual(payload["query"], REWRITE)
        self.assertEqual(payload["api_key"], "offline")
        self.assertEqual(payload["max_results"], 3)
        self.assertEqual(result["documents"][0].metadata["query"], REWRITE)
        self.assertEqual(result["question"], QUESTION)
        self.assertEqual(result["generation"], "Grounded answer")
        self.assertIn(QUESTION, self.answers[0])
        self.assertIn("Web policy", self.answers[0])

    def test_mixed_results_keep_local_evidence_and_original_constraints(self):
        result = self.ask(LOCAL, IRRELEVANT)
        self.assertEqual(result["question"], QUESTION)
        self.assertIn(LOCAL.page_content, self.answers[0])
        self.assertNotIn(IRRELEVANT.page_content, self.answers[0])
        self.assertIn("Web policy", self.answers[0])

    def test_relevant_results_skip_rewrite_and_web(self):
        result = self.ask(LOCAL)
        self.assertEqual(result["generation"], "Grounded answer")
        self.assertIn(LOCAL.page_content, self.answers[0])
        self.assertFalse(self.rewrites)
        self.post.assert_not_called()

    def test_missing_key_skips_rewrite_and_ungrounded_generation(self):
        self.ui.session_state.tavily_api_key = ""
        result = self.ask(IRRELEVANT)
        self.assertFalse(self.rewrites)
        self.post.assert_not_called()
        self.assertFalse(self.answers)
        self.assertIn("No relevant", result["generation"])

    def test_no_usable_search_hits_skips_generation(self):
        self.post.return_value.json.return_value = {"results": [{"content": "   "}, {}]}
        self.ask(IRRELEVANT)
        self.assertFalse(self.answers)
        self.post.assert_called_once()

    def test_blank_rewrite_preserves_local_evidence_without_search(self):
        self.rewrite = "  "
        result = self.ask(LOCAL, IRRELEVANT)
        self.post.assert_not_called()
        self.assertEqual(result["question"], QUESTION)
        self.assertIn(LOCAL.page_content, self.answers[0])

    def test_failed_rewrite_with_no_local_evidence_skips_generation(self):
        self.rewrite = None
        result = self.ask()
        self.assertTrue(self.rewrites)
        self.post.assert_not_called()
        self.assertFalse(self.answers)
        self.assertIn("No relevant", result["generation"])

    def test_failed_search_preserves_local_evidence_after_bounded_retries(self):
        self.post.side_effect = TimeoutError()
        with patch("time.sleep"):
            result = self.ask(LOCAL, IRRELEVANT)
        self.assertEqual(self.post.call_count, 3)
        self.assertEqual(result["documents"], [LOCAL])
        self.assertIn(QUESTION, self.answers[0])

    def last_search_message(self):
        """The last thing shown in (or done to) the web search status line."""
        name, args, _ = self.ui.empty.return_value.method_calls[-1]
        return name, *args

    def test_failed_search_stays_visible(self):
        self.post.return_value.status_code = 401
        self.post.return_value.json.return_value = {"detail": {"error": "Unauthorized"}}
        with patch("time.sleep"):
            self.ask(LOCAL, IRRELEVANT)
        message = self.last_search_message()
        self.assertEqual(message[0], "error")
        self.assertIn("API key is invalid", message[1])

    def test_empty_search_stays_visible(self):
        self.post.return_value.json.return_value = {"results": []}
        self.ask(IRRELEVANT)
        self.assertEqual(self.last_search_message(), ("warning", "No search results found"))

    def test_progress_is_cleared_when_search_succeeds_or_is_skipped(self):
        self.ask(IRRELEVANT)
        self.assertEqual(self.last_search_message(), ("empty",))
        self.rewrite = "  "
        self.ask(IRRELEVANT)
        self.assertEqual(self.last_search_message(), ("empty",))

    def test_multiline_and_prefixed_grade_json_rejects_irrelevant_doc(self):
        orig_model = self.model
        def multiline_model(prompt):
            text = prompt.to_string()
            if "grading the relevance" in text:
                if IRRELEVANT.page_content in text:
                    return 'Note {ignored}:\n{\n  "score": "no"\n}'
                return '{\n  "score": "YES"\n}'
            return orig_model(prompt)

        self.model = multiline_model
        result = self.ask(LOCAL, IRRELEVANT)

        self.assertEqual(len(self.rewrites), 1)
        self.post.assert_called_once()
        self.assertIn(LOCAL.page_content, self.answers[0])
        self.assertNotIn(IRRELEVANT.page_content, self.answers[0])
        self.assertEqual(result["generation"], "Grounded answer")
