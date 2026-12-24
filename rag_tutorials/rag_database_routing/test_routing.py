"""Exercise routing and fallback with provider calls mocked at the boundary."""

from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest
from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.outputs import ChatGeneration, ChatResult

import rag_database_routing as app


@pytest.mark.parametrize(
    "score, reply, expected",
    [(0.9, None, "products"), (0.2, " Support ", "support"), (0.1, "unknown", None), (0.0, "", None)],
)
def test_route_query(score, reply, expected):
    db = Mock()
    db.similarity_search_with_score.return_value = [(object(), score)]
    state = SimpleNamespace(openai_api_key="offline", databases={"products": db})
    with (
        patch.object(app.st, "session_state", state),
        patch.object(app.st, "error") as error,
        patch.object(app.Agent, "run", return_value=SimpleNamespace(content=reply)) as run,
    ):
        assert app.route_query("Can you help?") == expected
    error.assert_not_called()
    if score == 0.9:
        run.assert_not_called()
    else:
        run.assert_called_once_with("Can you help?")


def test_router_failure_does_not_request_web_fallback():
    state = SimpleNamespace(openai_api_key="offline", databases={})
    with (
        patch.object(app.st, "session_state", state),
        patch.object(app.Agent, "run", side_effect=TimeoutError),
        pytest.raises(RuntimeError, match="Routing failed"),
    ):
        app.route_query("Internal question")


def test_web_fallback_uses_installed_search_package():
    model = app.ChatOpenAI(api_key="offline")
    agent = app.create_fallback_agent(model)
    query = "Example topic"
    call = {"id": "call_1", "name": "web_research", "args": {"query": query}}
    result = {"title": "Example", "href": "https://example.org", "body": "Source text"}
    with (
        patch.object(app.ChatOpenAI, "_generate") as generate,
        patch.object(app, "DDGS") as search,
    ):
        search.return_value.text.return_value = [result]

        generate.side_effect = [
            ChatResult(generations=[ChatGeneration(message=message)])
            for message in (AIMessage(content="", tool_calls=[call]), AIMessage(content="Done"))
        ]
        response = agent.invoke({"messages": [HumanMessage(content=query)]})
    search.return_value.text.assert_called_once_with(query, backend="duckduckgo", max_results=5)
    assert "Source text" in response["messages"][-2].content
