"""Exercise routing, model configuration, and fallback with provider calls mocked."""

import os
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, patch

from agno.models.openai import OpenAIResponses
from agno.run.base import RunStatus
from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.outputs import ChatGeneration, ChatResult
import pytest

import rag_database_routing as app


@pytest.mark.parametrize(
    "score, reply, expected",
    [
        (0.9, None, "products"),
        (0.2, " Support ", "support"),
        (0.1, "none", None),
        (0.0, "", None),
    ],
)
def test_route_query(score, reply, expected):
    db = Mock()
    db.similarity_search_with_score.return_value = [(object(), score)]
    # The session has stored documents in both databases the cases route to.
    state = SimpleNamespace(openai_api_key="offline", databases={"products": db, "support": db})
    with (
        patch.object(app.st, "session_state", state),
        patch.object(app.st, "error") as error,
        patch.object(
            app.Agent,
            "run",
            return_value=SimpleNamespace(status=RunStatus.completed, content=reply),
        ) as run,
    ):
        assert app.route_query("Can you help?") == expected
    error.assert_not_called()
    if score == 0.9:
        run.assert_not_called()
    else:
        run.assert_called_once_with("Can you help?")


@pytest.mark.parametrize("reply", ["finance", " Support ", "'finance'"])
def test_router_choice_without_session_documents_stops_instead_of_web_fallback(reply):
    """A valid database without documents in this session is not a no-match."""
    db = Mock()
    db.similarity_search_with_score.return_value = [(object(), 0.2)]
    state = SimpleNamespace(openai_api_key="offline", databases={"products": db})
    with (
        patch.object(app.st, "session_state", state),
        patch.object(app.st, "success") as success,
        patch.object(
            app.Agent,
            "run",
            return_value=SimpleNamespace(status=RunStatus.completed, content=reply),
        ),
        pytest.raises(app.NoDocumentsError, match="has no documents in this session") as raised,
    ):
        app.route_query("What was revenue?")
    assert raised.value.db_type == reply.strip(" '").lower()
    assert isinstance(raised.value, RuntimeError)
    success.assert_not_called()


def test_router_choice_with_no_databases_at_all_stops_instead_of_web_fallback():
    state = SimpleNamespace(openai_api_key="offline", databases={})
    chosen = SimpleNamespace(status=RunStatus.completed, content="products")
    with (
        patch.object(app.st, "session_state", state),
        patch.object(app.Agent, "run", return_value=chosen),
        pytest.raises(app.NoDocumentsError, match="Product Information"),
    ):
        app.route_query("What does the widget weigh?")


def test_router_exception_does_not_request_web_fallback():
    state = SimpleNamespace(openai_api_key="offline", databases={})
    with (
        patch.object(app.st, "session_state", state),
        patch.object(app.Agent, "run", side_effect=TimeoutError),
        pytest.raises(RuntimeError, match="Routing failed"),
    ):
        app.route_query("Internal question")


def test_router_error_status_raises_instead_of_web_fallback():
    state = SimpleNamespace(openai_api_key="offline", databases={})
    failed_run = SimpleNamespace(status=RunStatus.error, content="provider offline")
    with (
        patch.object(app.st, "session_state", state),
        patch.object(app.Agent, "run", return_value=failed_run),
        pytest.raises(RuntimeError, match="provider offline"),
    ):
        app.route_query("Internal question")


@pytest.mark.parametrize("bad_reply", [None, "```", 'n"one', '""', "unexpected text"])
def test_router_unexpected_output_raises_instead_of_web_fallback(bad_reply):
    state = SimpleNamespace(openai_api_key="offline", databases={})
    bad_run = SimpleNamespace(status=RunStatus.completed, content=bad_reply)
    with (
        patch.object(app.st, "session_state", state),
        patch.object(app.Agent, "run", return_value=bad_run),
        pytest.raises(RuntimeError, match="Routing failed"),
    ):
        app.route_query("Internal question")


def test_fallback_agent_http_payload_sets_reasoning_effort_none():
    import json
    import httpx

    captured = []

    def handler(request):
        captured.append((request.url.path, json.loads(request.content)))
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-offline",
                "object": "chat.completion",
                "created": 1,
                "model": app.DEFAULT_OPENAI_MODEL,
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": "Fallback answer"},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
            },
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as http_client:
        llm = app.build_chat_model(app.DEFAULT_OPENAI_MODEL, "offline", http_client=http_client)
        agent = app.create_fallback_agent(llm)
        response = agent.invoke({"messages": [HumanMessage(content="Latest news")]})

    assert response["messages"][-1].content == "Fallback answer"
    path, body = captured[0]
    assert path == "/v1/chat/completions"
    assert body["model"] == "gpt-6-luna"
    assert body["reasoning_effort"] == "none"
    assert "web_research" in {t["function"]["name"] for t in body["tools"]}


def test_web_fallback_uses_installed_search_package():
    model = app.build_chat_model(app.DEFAULT_OPENAI_MODEL, "offline")
    assert model.reasoning_effort == "none"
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


def test_initialize_models_uses_per_session_key_and_openai_model():
    state = SimpleNamespace(
        openai_api_key="session-key",
        qdrant_url="https://example.qdrant.tech",
        qdrant_api_key="qdrant-key",
        embeddings=None,
        llm=None,
        databases={},
        collection_namespaces={},
    )
    with (
        patch.dict(os.environ, {}, clear=True),
        patch.object(app.st, "session_state", state),
        patch.object(app, "OpenAIEmbeddings") as mock_embeddings,
        patch.object(app, "QdrantClient", return_value=MagicMock()),
        patch.object(app, "Qdrant"),
    ):
        assert app.initialize_models() is True
        assert os.environ.get("OPENAI_API_KEY") is None

    mock_embeddings.assert_called_once_with(model="text-embedding-3-small", api_key="session-key")
    assert state.llm.model_name == "gpt-6-luna"
    assert state.llm.reasoning_effort == "none"
    assert state.llm.openai_api_key.get_secret_value() == "session-key"


def test_non_gpt6_override_omits_reasoning_effort_and_router_uses_responses():
    state = SimpleNamespace(openai_api_key="session-key")
    with (
        patch.dict(os.environ, {"OPENAI_MODEL": " gpt-4.1-mini "}, clear=True),
        patch.object(app.st, "session_state", state),
    ):
        llm = app.build_chat_model(app.get_openai_model_id(), "session-key")
        router = app.create_routing_agent()

    assert llm.model_name == "gpt-4.1-mini"
    assert llm.reasoning_effort is None
    assert isinstance(router.model, OpenAIResponses)
    assert router.model.id == "gpt-4.1-mini"
