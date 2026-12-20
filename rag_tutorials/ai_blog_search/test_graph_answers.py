"""Offline answer-path regressions using the application's compiled LangGraph."""

import importlib.util
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.runnables import RunnableLambda
from langchain_core.tools import tool
import streamlit as st


class ScriptedChatModel(FakeMessagesListChatModel):
    """Replace only the model boundary; keep graph, tools, and prompts real."""

    def bind_tools(self, tools, **kwargs):
        return self

    def with_structured_output(self, schema, **kwargs):
        return self | RunnableLambda(
            lambda message: schema.model_validate_json(message.content)
        )


spec = importlib.util.spec_from_file_location(
    "blog_search_app", Path(__file__).with_name("app.py")
)
app = importlib.util.module_from_spec(spec)
with (
    patch.object(st, "set_page_config"),
    patch.object(st, "header"),
    patch.object(st, "session_state", {"qdrant_host": "", "qdrant_api_key": "", "gemini_api_key": ""}),
):
    spec.loader.exec_module(app)


class GraphAnswerTests(unittest.TestCase):
    def run_graph(self, responses):
        retrieved = []

        @tool
        def search_blogs(query: str) -> str:
            """Retrieve the example blog passage matching a query."""
            retrieved.append(query)
            return "The example blog explains hybrid retrieval."

        models = [ScriptedChatModel(responses=[response]) for response in responses]
        with (
            patch.object(app, "ChatGoogleGenerativeAI", side_effect=models) as factory,
            patch.object(app.st, "session_state", SimpleNamespace(gemini_api_key="offline-test")),
        ):
            graph = app.get_graph(search_blogs)
            answer = app.generate_message(
                graph, {"messages": [HumanMessage(content="How can you help me?")]}
            )
        self.assertEqual(factory.call_count, len(models))
        for call in factory.call_args_list:
            self.assertEqual(call.kwargs.get("model"), app.CHAT_MODEL)
        return answer, retrieved

    def test_chat_model_defaults_to_gemini_helium(self):
        self.assertEqual(app.CHAT_MODEL, "gemini-helium")

    def test_direct_answer_without_retrieval_is_displayed(self):
        answer, retrieved = self.run_graph([AIMessage(content="I can answer questions about your blog posts.")])
        self.assertEqual(answer, "I can answer questions about your blog posts.")
        self.assertEqual(retrieved, [])

    def test_direct_answer_extracts_text_from_content_blocks(self):
        answer, retrieved = self.run_graph([
            AIMessage(content=[
                {"type": "text", "text": "Please provide a blog URL."},
                {"type": "image_url", "image_url": {"url": "https://example.com/chart.png"}},
                " Then ask a question.",
            ])
        ])
        self.assertEqual(answer, "Please provide a blog URL. Then ask a question.")
        self.assertEqual(retrieved, [])

    def test_retrieval_returns_generated_answer_not_tool_call_text(self):
        answer, retrieved = self.run_graph([
            AIMessage(content="I will search the posts.", tool_calls=[{
                "name": "search_blogs", "args": {"query": "hybrid retrieval"}, "id": "call-1"
            }]),
            AIMessage(content='{"binary_score": "yes"}'),
            AIMessage(content="Hybrid retrieval combines keyword and semantic search."),
        ])
        self.assertEqual(answer, "Hybrid retrieval combines keyword and semantic search.")
        self.assertEqual(retrieved, ["hybrid retrieval"])

    def test_answer_after_query_rewrite_is_displayed(self):
        answer, retrieved = self.run_graph([
            AIMessage(content="Searching now.", tool_calls=[{
                "name": "search_blogs", "args": {"query": "unclear question"}, "id": "call-2"
            }]),
            AIMessage(content='{"binary_score": "no"}'),
            AIMessage(content="Which blog post should I use?"),
            AIMessage(content="Please specify the blog post you want to discuss."),
        ])
        self.assertEqual(answer, "Please specify the blog post you want to discuss.")
        self.assertEqual(retrieved, ["unclear question"])


if __name__ == "__main__":
    unittest.main()
