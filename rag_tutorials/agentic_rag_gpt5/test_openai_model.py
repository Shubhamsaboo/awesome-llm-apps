"""Offline checks that the RAG agent calls a supported OpenAI model the right way.

gpt-5 shuts down on Dec 11, 2026. Its replacement, gpt-6.2-sol, only calls tools
through the Responses API. These tests stream a real agno agent run, as the app
does, against a fake HTTP transport and check every request: endpoint, model id
and the knowledge search tool. No network access and no API key are needed.
"""

import importlib
import json
import socket
import sys
import threading

import dotenv
import httpx
import pytest
from agno.knowledge.knowledge import Knowledge
from agno.models.openai import OpenAIChat, OpenAIResponses


def sse(events):
    return "".join(f"event: {event['type']}\ndata: {json.dumps(event)}\n\n" for event in events).encode()


def response_object(number, model, status, output):
    return {
        "id": f"resp_{number}",
        "object": "response",
        "created_at": 0,
        "status": status,
        "model": model,
        "output": output,
        "parallel_tool_calls": True,
        "tool_choice": "auto",
        "tools": [],
        "usage": {"input_tokens": 1, "output_tokens": 1, "total_tokens": 2} if status == "completed" else None,
    }


def tool_call_stream(number, model, name, arguments):
    item = {"type": "function_call", "id": "fc_1", "call_id": "call_1", "name": name, "arguments": "", "status": "in_progress"}
    done = dict(item, arguments=json.dumps(arguments), status="completed")
    return [
        {"type": "response.created", "sequence_number": 0, "response": response_object(number, model, "in_progress", [])},
        {"type": "response.output_item.added", "sequence_number": 1, "output_index": 0, "item": item},
        {"type": "response.function_call_arguments.delta", "sequence_number": 2, "output_index": 0, "item_id": "fc_1", "delta": json.dumps(arguments)},
        {"type": "response.output_item.done", "sequence_number": 3, "output_index": 0, "item": done},
        {"type": "response.completed", "sequence_number": 4, "response": response_object(number, model, "completed", [done])},
    ]


def text_stream(number, model, chunks):
    events = [{"type": "response.created", "sequence_number": 0, "response": response_object(number, model, "in_progress", [])}]
    for index, chunk in enumerate(chunks, start=1):
        events.append(
            {
                "type": "response.output_text.delta",
                "sequence_number": index,
                "item_id": "msg_1",
                "output_index": 0,
                "content_index": 0,
                "delta": chunk,
                "logprobs": [],
            }
        )
    message = {
        "type": "message",
        "id": "msg_1",
        "status": "completed",
        "role": "assistant",
        "content": [{"type": "output_text", "text": "".join(chunks), "annotations": []}],
    }
    events.append({"type": "response.completed", "sequence_number": len(chunks) + 1, "response": response_object(number, model, "completed", [message])})
    return events


class FakeStreamingResponsesAPI:
    """Streams scripted Responses API events for POST /v1/responses and records each request."""

    def __init__(self, scripts):
        self.scripts = list(scripts)
        self.requests = []
        self._lock = threading.Lock()

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content) if request.content else {}
        with self._lock:
            self.requests.append({"method": request.method, "path": request.url.path, "body": body})
            number = len(self.requests)
            script = self.scripts.pop(0)
        if request.method != "POST" or request.url.path != "/v1/responses":
            return httpx.Response(404, json={"error": {"message": "unexpected endpoint", "type": "invalid_request_error"}})
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=sse(script(number, body.get("model"))))


@pytest.fixture(autouse=True)
def offline(monkeypatch, tmp_path):
    """Fail on any real network connection, keep telemetry off, and ignore any local .env."""

    def refuse(*args, **kwargs):
        raise RuntimeError("network access attempted in an offline test")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(dotenv, "load_dotenv", lambda *args, **kwargs: False)
    monkeypatch.setenv("AGNO_TELEMETRY", "false")
    # Without a key the script stops at its welcome screen instead of loading URLs.
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_MODEL", raising=False)
    monkeypatch.chdir(tmp_path)


@pytest.fixture
def app():
    sys.modules.pop("agentic_rag_gpt5", None)
    return importlib.import_module("agentic_rag_gpt5")


@pytest.mark.parametrize("value", [None, "", "   ", "\n"])
def test_unset_or_blank_env_falls_back_to_the_replacement_model(monkeypatch, app, value):
    if value is not None:
        monkeypatch.setenv("OPENAI_MODEL", value)
    assert app.get_openai_model_id() == "gpt-6.2-sol"
    assert app.create_agent(Knowledge(), "sk-test").model.id == "gpt-6.2-sol"


def test_env_override_and_explicit_id(monkeypatch, app):
    monkeypatch.setenv("OPENAI_MODEL", " gpt-6.1-terra ")
    assert app.create_agent(Knowledge(), "sk-test").model.id == "gpt-6.1-terra"
    assert app.create_agent(Knowledge(), "sk-test", model_id="gpt-6-luna").model.id == "gpt-6-luna"


def test_agent_uses_the_responses_api_with_the_given_key(app):
    agent = app.create_agent(Knowledge(), "sk-from-sidebar")
    assert isinstance(agent.model, OpenAIResponses)
    assert not isinstance(agent.model, OpenAIChat)
    assert agent.model.api_key == "sk-from-sidebar"
    assert agent.model._using_reasoning_model()
    assert agent.model.temperature is None
    assert agent.search_knowledge is True


def test_urls_are_inserted_once_with_the_agno3_api(monkeypatch, app):
    """agno 3.x removed Knowledge.add_content; URL loading must call insert()."""
    calls = []
    # raising=True (the default) also proves insert exists on the real class.
    monkeypatch.setattr(Knowledge, "insert", lambda self, *args, **kwargs: calls.append((args, kwargs)))
    knowledge = Knowledge()
    loaded = set()

    assert app.add_url_to_knowledge(knowledge, "https://example.test/a", loaded) is True
    assert app.add_url_to_knowledge(knowledge, "https://example.test/a", loaded) is False
    assert app.add_url_to_knowledge(knowledge, "https://example.test/b", loaded) is True

    assert calls == [((), {"url": "https://example.test/a"}), ((), {"url": "https://example.test/b"})]
    assert loaded == {"https://example.test/a", "https://example.test/b"}


def test_failed_insert_is_not_marked_loaded(monkeypatch, app):
    def fail(self, *args, **kwargs):
        raise RuntimeError("fetch failed")

    monkeypatch.setattr(Knowledge, "insert", fail)
    loaded = set()
    with pytest.raises(RuntimeError):
        app.add_url_to_knowledge(Knowledge(), "https://example.test/a", loaded)
    assert loaded == set()


def test_streamed_run_calls_knowledge_search_through_the_responses_endpoint(app):
    agent = app.create_agent(Knowledge(), "sk-test")
    api = FakeStreamingResponsesAPI(
        [
            lambda number, model: tool_call_stream(number, model, "search_knowledge_base", {"query": "MCP vs A2A"}),
            lambda number, model: text_stream(number, model, ["MCP connects tools; ", "A2A connects agents."]),
        ]
    )
    agent.model.http_client = httpx.Client(transport=httpx.MockTransport(api))

    # The app reads chunk.content from a streamed run in the same way.
    answer = ""
    for chunk in agent.run("How do MCP and A2A differ?", stream=True):
        if getattr(chunk, "content", None) and isinstance(chunk.content, str):
            answer += chunk.content

    assert answer == "MCP connects tools; A2A connects agents."
    assert len(api.requests) == 2
    for request in api.requests:
        assert request["method"] == "POST"
        assert request["path"] == "/v1/responses"
        body = request["body"]
        assert body["model"] == "gpt-6.2-sol"
        assert body["stream"] is True
        assert "temperature" not in body
        assert (body.get("reasoning") or {}).get("effort") != "none"
        assert "search_knowledge_base" in {tool.get("name") for tool in body.get("tools", [])}

    # The search result went back to the model as the tool output.
    second_input = api.requests[1]["body"].get("input", [])
    assert any(item.get("type") == "function_call_output" and item.get("call_id") == "call_1" for item in second_input)
