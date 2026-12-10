import json
import logging
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from types import SimpleNamespace

import httpx
import pytest
from langchain_core.messages import AIMessage

import tools


@pytest.fixture
def context_http(monkeypatch):
    """Use the real search tool and SDK over loopback HTTP with synthetic provider payloads."""
    state = {
        "status": 200,
        "body": {
            "results": [
                {
                    "url": "https://example.com/source",
                    "title": "Source",
                    "highlights": {
                        "code": "SUCCESS",
                        "highlights": ["First", "Second"],
                    },
                }
            ]
        },
        "requests": [],
        "transport_error": None,
    }

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            payload = self.rfile.read(int(self.headers["Content-Length"]))
            state["requests"].append(
                {
                    "path": self.path,
                    "body": json.loads(payload),
                    "authorization": self.headers.get("Authorization"),
                }
            )
            self.send_response(state["status"])
            self.send_header("Content-Type", "application/json")
            if state["status"] == 302:
                self.send_header("Location", "/redirected")
            self.end_headers()
            body = state["body"]
            self.wfile.write(
                body if isinstance(body, bytes) else json.dumps(body).encode()
            )

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    original = httpx.HTTPTransport.handle_request

    def send(transport, request):
        assert request.url.host == "api.context.dev"
        assert request.url.path == "/v1/web/search"
        if state["transport_error"]:
            raise state["transport_error"]
        request.url = request.url.copy_with(
            scheme="http", host="127.0.0.1", port=server.server_port
        )
        return original(transport, request)

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", send)
    monkeypatch.setenv("WEB_SEARCH_PROVIDER", "context")
    monkeypatch.setenv("CONTEXT_DEV_API_KEY", "synthetic-context-key")
    monkeypatch.setenv("CONTEXT_DEV_BASE_URL", "https://untrusted.example/")
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)
    try:
        yield state
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def test_context_native_tool_sends_highlights_to_fixed_origin(context_http):
    result = tools.internet_search.invoke(
        {"query": "  solar panels  ", "max_results": 5}
    )
    assert result == [
        {
            "url": "https://example.com/source",
            "title": "Source",
            "content": "First\nSecond",
        }
    ]
    assert context_http["requests"] == [
        {
            "path": "/v1/web/search",
            "authorization": "Bearer synthetic-context-key",
            "body": {
                "query": "solar panels",
                "numResults": 5,
                "highlightsOptions": {"enabled": True, "maxCharacters": 3000},
                "timeoutOpts": {"milliseconds": 15000, "behavior": "fail"},
            },
        }
    ]


def test_context_malformed_neighbors_and_unavailable_highlights(context_http):
    context_http["body"] = {
        "results": [
            None,
            {"url": "javascript:alert(1)", "description": "unsafe"},
            {"url": "https://user:pass@example.com/", "description": "credentials"},
            {
                "url": "https://example.com/no-title",
                "description": "普通描述",
                "highlights": {"code": "FUTURE_STATUS"},
            },
            {
                "url": "https://example.com/broken",
                "title": 42,
                "description": "Fallback",
                "highlights": {"code": "SUCCESS", "highlights": [42]},
            },
            {
                "url": "https://example.com/empty",
                "highlights": {"code": "SUCCESS", "highlights": []},
            },
        ]
    }
    assert tools.internet_search.invoke({"query": "evidence"}) == [
        {"url": "https://example.com/no-title", "title": "", "content": "普通描述"},
        {"url": "https://example.com/broken", "title": "", "content": "Fallback"},
    ]


@pytest.mark.parametrize(
    "payload", [{"partial": True, "results": []}, {"results": None}, ["bad"]]
)
def test_context_partial_or_invalid_response_is_failed(context_http, payload):
    context_http["body"] = payload
    result = tools.internet_search.invoke({"query": "evidence"})
    assert len(result) == 1 and "error" in result[0]
    assert "Context.dev" in result[0]["error"]


def test_context_empty_success_and_content_bound(context_http):
    context_http["body"] = {"results": []}
    assert tools.internet_search.invoke({"query": "evidence"}) == []
    context_http["body"] = {
        "results": [{"url": "https://example.com/", "description": "x" * 4000}]
    }
    assert (
        len(tools.internet_search.invoke({"query": "evidence"})[0]["content"]) == 3000
    )


@pytest.mark.parametrize("status", [302, 401, 402, 403, 429, 500])
def test_context_http_failures_are_safe_and_not_retried(
    context_http, caplog, capsys, status
):
    caplog.set_level(logging.DEBUG)
    context_http.update(
        status=status,
        body={
            "error": "synthetic-context-key",
            "detail": "escaped \\'synthetic-context-key\\'",
        },
    )
    result = tools.internet_search.invoke({"query": "evidence"})
    assert len(context_http["requests"]) == 1
    assert len(result) == 1 and "error" in result[0]
    assert "Context.dev" in result[0]["error"] and str(status) in result[0]["error"]
    output = capsys.readouterr()
    assert (
        "synthetic-context-key"
        not in str(result) + output.out + output.err + caplog.text
    )


@pytest.mark.parametrize("error_type", [httpx.ConnectError, httpx.ReadTimeout])
def test_context_transport_failures_do_not_expose_credentials(
    context_http, caplog, capsys, error_type
):
    caplog.set_level(logging.DEBUG)
    context_http["transport_error"] = error_type(
        "transport contained \\'synthetic-context-key\\'"
    )
    result = tools.internet_search.invoke({"query": "evidence"})
    assert len(result) == 1 and "error" in result[0]
    assert "Context.dev" in result[0]["error"]
    output = capsys.readouterr()
    assert (
        "synthetic-context-key"
        not in str(result) + output.out + output.err + caplog.text
    )


def test_context_invalid_json_does_not_expose_payload(context_http, caplog, capsys):
    caplog.set_level(logging.DEBUG)
    context_http["body"] = b"invalid-json-synthetic-context-key"
    result = tools.internet_search.invoke({"query": "evidence"})
    assert len(result) == 1 and "error" in result[0]
    output = capsys.readouterr()
    assert (
        "synthetic-context-key"
        not in str(result) + output.out + output.err + caplog.text
    )


def test_context_input_limits_prevent_billable_requests(context_http):
    for query in ["", " ", "x" * 501, "😀" * 501]:
        assert "error" in tools._do_internet_search(query)[0]
    for count in [0, 101, True]:
        assert "error" in tools._do_internet_search("evidence", count)[0]
    assert context_http["requests"] == []
    tools._do_internet_search("😀" * 500, 1)
    assert len(context_http["requests"]) == 1


def test_selected_context_key_is_required_without_tavily_fallback(
    context_http, monkeypatch
):
    monkeypatch.delenv("CONTEXT_DEV_API_KEY")
    monkeypatch.setenv("TAVILY_API_KEY", "different-provider-key")
    result = tools._do_internet_search("evidence")
    assert "CONTEXT_DEV_API_KEY" in result[0]["error"]
    assert context_http["requests"] == []


def test_unknown_provider_fails_closed(context_http, monkeypatch):
    monkeypatch.setenv("WEB_SEARCH_PROVIDER", "other")
    assert "WEB_SEARCH_PROVIDER" in tools._do_internet_search("evidence")[0]["error"]
    assert context_http["requests"] == []


def test_tavily_remains_the_default(context_http, monkeypatch):
    calls = []
    monkeypatch.delenv("WEB_SEARCH_PROVIDER")
    monkeypatch.setenv("TAVILY_API_KEY", "synthetic-tavily-key")

    class Tavily:
        def __init__(self, api_key):
            assert api_key == "synthetic-tavily-key"

        def search(self, **kwargs):
            calls.append(kwargs)
            return {
                "results": [
                    {
                        "url": "https://example.com/",
                        "title": "Tavily",
                        "content": "Existing",
                    }
                ]
            }

    monkeypatch.setattr(tools, "TavilyClient", Tavily)
    assert tools._do_internet_search("evidence")[0]["title"] == "Tavily"
    assert len(calls) == 1 and not context_http["requests"]


def test_native_research_preserves_context_source_cards_and_search_budget(
    context_http, monkeypatch
):
    def create_agent(**kwargs):
        def invoke(state):
            search = kwargs["tools"][0]
            search("solar panels")
            assert "budget" in search("second")[0]["error"]
            return {"messages": [AIMessage(content="Evidence summary.")]}

        return SimpleNamespace(invoke=invoke)

    monkeypatch.setattr("deepagents.create_deep_agent", create_agent)
    monkeypatch.setattr("langchain_openai.ChatOpenAI", lambda **kwargs: None)
    result = tools.research.invoke({"query": "solar panels"})
    assert result == {
        "summary": "Evidence summary.",
        "sources": [
            {
                "url": "https://example.com/source",
                "title": "Source",
                "content": "First\nSecond",
                "status": "found",
            }
        ],
    }
    assert len(context_http["requests"]) == 1


def test_native_research_exposes_safe_context_failure_card(context_http, monkeypatch):
    context_http.update(status=401, body={"error": "synthetic-context-key"})

    def create_agent(**kwargs):
        def invoke(state):
            kwargs["tools"][0]("solar panels")
            return {"messages": [AIMessage(content="Search unavailable.")]}

        return SimpleNamespace(invoke=invoke)

    monkeypatch.setattr("deepagents.create_deep_agent", create_agent)
    monkeypatch.setattr("langchain_openai.ChatOpenAI", lambda **kwargs: None)
    result = tools.research.invoke({"query": "solar panels"})
    assert result["sources"][0]["status"] == "failed"
    assert "401" in result["sources"][0]["content"]
    assert "synthetic-context-key" not in str(result)


def test_agent_startup_validates_selected_provider_key(context_http, monkeypatch):
    import agent

    monkeypatch.setenv("OPENAI_API_KEY", "synthetic-model-key")
    monkeypatch.setattr(agent, "ChatOpenAI", lambda **kwargs: None)
    monkeypatch.setattr(
        agent,
        "create_deep_agent",
        lambda **kwargs: SimpleNamespace(with_config=lambda config: config),
    )
    assert agent.build_agent() == {"recursion_limit": 100}
    monkeypatch.delenv("CONTEXT_DEV_API_KEY")
    with pytest.raises(RuntimeError, match="CONTEXT_DEV_API_KEY"):
        agent.build_agent()
