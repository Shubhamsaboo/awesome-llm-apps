"""The web fallback must search with the declared dependencies and label honestly.

Offline: python -m unittest test_web_search_fallback. The ddgs package and the
LangGraph agent are the real ones from requirements.txt; only the search
engines' HTTP layer and the chat model are replaced.
"""

import importlib.util
import unittest
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock, patch

from ddgs.base import BaseSearchEngine
from ddgs.results import TextResult
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, ToolMessage

import rag_database_routing as app

QUESTION = "Who maintains Qdrant?"
RESULTS = [
    TextResult(title="Qdrant - Vector Search Engine", href="https://qdrant.tech/",
               body="Qdrant is an open-source vector search engine written in Rust."),
    TextResult(title="Qdrant on GitHub", href="https://github.com/qdrant/qdrant",
               body="Qdrant is maintained by Qdrant Solutions GmbH."),
]


@contextmanager
def search_engines(results=None, error=None):
    """Answer every ddgs engine request offline, below the real DDGS.text code."""
    queries = []

    def search(engine, query, **kwargs):
        queries.append(query)
        if error:
            raise error
        return list(results or [])

    with patch.object(BaseSearchEngine, "search", search):
        yield queries


class ToolCallingModel(GenericFakeChatModel):
    """Plays back scripted model turns and records what the agent sent it."""
    seen: Any = None

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, *args, **kwargs):
        self.seen.append(list(messages))
        return super()._generate(messages, *args, **kwargs)


def search_call(query=QUESTION):
    return AIMessage(content="", tool_calls=[
        {"name": "web_research", "args": {"query": query}, "id": "call-1"}])


class DeclaredSearchDependencyTests(unittest.TestCase):
    def test_search_runs_on_the_declared_package(self):
        requirements = Path(__file__).with_name("requirements.txt").read_text().split()
        self.assertTrue(any(line.startswith("ddgs") for line in requirements))
        self.assertFalse(any("duckduckgo" in line for line in requirements))
        # The pinned LangChain search tool needs a package this app does not install.
        self.assertIsNone(importlib.util.find_spec("duckduckgo_search"))
        self.assertFalse(hasattr(app, "DuckDuckGoSearchRun"))

    def test_real_ddgs_client_returns_title_link_and_text(self):
        with search_engines(RESULTS) as queries:
            results = app.search_web(QUESTION, max_results=2)
        self.assertEqual(queries[0], QUESTION)
        self.assertEqual(len(results), 2)
        self.assertEqual({tuple(sorted(result)) for result in results}, {("body", "href", "title")})
        self.assertEqual({result["href"] for result in results},
                         {"https://qdrant.tech/", "https://github.com/qdrant/qdrant"})

    def test_result_limit_is_passed_to_ddgs(self):
        with search_engines(RESULTS):
            self.assertEqual(len(app.search_web(QUESTION, max_results=1)), 1)

    def test_no_results_and_engine_errors_raise(self):
        for engines in (search_engines([]), search_engines(error=TimeoutError("timed out"))):
            with engines, self.assertRaises(Exception):
                app.search_web(QUESTION)

    def test_results_are_formatted_for_the_model(self):
        text = app.format_search_results([
            {"title": "Qdrant", "href": "https://qdrant.tech/", "body": "Vector search."},
            {"title": "", "href": "https://example.com/", "body": None},
            {"title": " ", "href": "", "body": ""},
            {},
        ])
        self.assertEqual(text, "Qdrant\nhttps://qdrant.tech/\nVector search.\n\nhttps://example.com/")
        self.assertEqual(app.format_search_results([]), "")


class WebFallbackTests(unittest.TestCase):
    def ask(self, *turns):
        self.model = ToolCallingModel(messages=iter(turns), seen=[])
        self.ui = MagicMock()
        self.ui.session_state = SimpleNamespace(llm=self.model)
        with patch.object(app, "st", self.ui):
            answer, documents = app._handle_web_fallback(QUESTION)
        self.assertEqual(documents, [])
        return answer

    def tool_output(self):
        return [message.content for message in self.model.seen[-1]
                if isinstance(message, ToolMessage)]

    def assert_general(self, answer, text):
        self.assertEqual(answer, f"{app.GENERAL_ANSWER_LABEL}\n{text}")
        self.assertNotIn(app.WEB_ANSWER_LABEL, answer)
        self.ui.warning.assert_called_once()

    def test_successful_search_is_given_to_the_model_and_labelled_as_web(self):
        with search_engines(RESULTS) as queries:
            answer = self.ask(search_call(), AIMessage(content="Qdrant Solutions GmbH maintains it."))
        self.assertEqual(set(queries), {QUESTION})   # ddgs asks several engines
        self.assertEqual(answer, f"{app.WEB_ANSWER_LABEL}\nQdrant Solutions GmbH maintains it.")
        output, = self.tool_output()
        self.assertIn("Qdrant is maintained by Qdrant Solutions GmbH.", output)
        self.assertIn("https://github.com/qdrant/qdrant", output)
        self.ui.warning.assert_not_called()

    def test_failed_search_is_not_labelled_as_web_research(self):
        with search_engines(error=ConnectionError("network unreachable")):
            answer = self.ask(search_call(), AIMessage(content="I believe a company maintains it."))
        output, = self.tool_output()
        self.assertIn("Web search is unavailable", output)
        self.assertIn("No web results were retrieved", output)
        self.assert_general(answer, "I believe a company maintains it.")

    def test_search_without_results_is_not_labelled_as_web_research(self):
        with search_engines([]):
            answer = self.ask(search_call(), AIMessage(content="I am not sure."))
        self.assert_general(answer, "I am not sure.")

    def test_missing_search_package_is_not_labelled_as_web_research(self):
        with patch.object(app, "DDGS", side_effect=ImportError("No module named 'ddgs'")):
            answer = self.ask(search_call(), AIMessage(content="From memory: a company."))
        self.assertIn("No module named 'ddgs'", self.tool_output()[0])
        self.assert_general(answer, "From memory: a company.")

    def test_answer_without_any_search_is_not_labelled_as_web_research(self):
        with search_engines(RESULTS) as queries:
            answer = self.ask(AIMessage(content="No need to search: a company."))
        self.assertEqual(queries, [])
        self.assert_general(answer, "No need to search: a company.")

    def test_one_successful_search_among_failures_counts_as_web_research(self):
        attempts = []

        def flaky(query, max_results=5):
            attempts.append(query)
            if len(attempts) == 1:
                raise TimeoutError("timed out")
            return [{"title": "Qdrant", "href": "https://qdrant.tech/", "body": "Vector search."}]

        with patch.object(app, "search_web", flaky):
            answer = self.ask(search_call("first"), search_call("second"),
                              AIMessage(content="Found it."))
        self.assertEqual(attempts, ["first", "second"])
        self.assertEqual(answer, f"{app.WEB_ANSWER_LABEL}\nFound it.")

    def test_agent_failure_falls_back_to_a_labelled_general_answer(self):
        with search_engines(RESULTS), \
                patch.object(app, "create_fallback_agent") as create:
            create.return_value.invoke.side_effect = RuntimeError("recursion limit")
            answer = self.ask(AIMessage(content="General knowledge answer."))
        self.assert_general(answer, "General knowledge answer.")

    def test_empty_agent_answer_falls_back_to_a_labelled_general_answer(self):
        with search_engines(RESULTS):
            answer = self.ask(search_call(), AIMessage(content=""),
                              AIMessage(content="General knowledge answer."))
        self.assert_general(answer, "General knowledge answer.")


if __name__ == "__main__":
    unittest.main()
