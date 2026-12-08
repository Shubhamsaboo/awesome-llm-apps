"""Offline checks that the advisor calls a supported OpenAI model the right way.

gpt-5-mini shuts down on Dec 11, 2026. Its replacement, gpt-6.1-terra, only calls
tools through the Responses API. These tests run the real agno agent, with a fake
E2B sandbox and a fake HTTP transport, and check every request: endpoint, model
id and tools. No network access and no API key are needed.
"""

import inspect
import json
import socket
import threading
from types import SimpleNamespace

import httpx
import pytest
from agno.models.openai import OpenAIChat, OpenAIResponses

import life_insurance_advisor_agent as app

FINAL_JSON = {
    "coverage_amount": 1000000,
    "coverage_currency": "USD",
    "breakdown": {"income_replacement": 900000, "debt_obligations": 200000, "assets_offset": -100000, "methodology": "PV"},
    "assumptions": {"income_replacement_years": 10, "real_discount_rate": "2%", "additional_notes": ""},
    "recommendations": [],
    "research_notes": "Test.",
    "timestamp": "2026-12-08T00:00:00Z",
}


class FakeSandbox:
    """Stands in for an E2B sandbox so no sandbox is created over the network."""

    def __init__(self):
        self.code_runs = []

    def run_code(self, code):
        self.code_runs.append(code)
        return SimpleNamespace(error=None, logs='{"coverage_amount": 1000000}', results=[])


class FakeResponsesAPI:
    """Answers POST /v1/responses with scripted outputs and records each request."""

    def __init__(self, outputs):
        self.outputs = list(outputs)
        self.requests = []
        self._lock = threading.Lock()

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content) if request.content else {}
        with self._lock:
            self.requests.append({"method": request.method, "path": request.url.path, "body": body})
            number = len(self.requests)
            output = self.outputs.pop(0)
        if request.method != "POST" or request.url.path != "/v1/responses":
            return httpx.Response(404, json={"error": {"message": "unexpected endpoint", "type": "invalid_request_error"}})
        return httpx.Response(
            200,
            json={
                "id": f"resp_{number}",
                "object": "response",
                "created_at": 0,
                "status": "completed",
                "model": body.get("model"),
                "output": [output],
                "parallel_tool_calls": True,
                "tool_choice": "auto",
                "tools": [],
                "usage": {"input_tokens": 1, "output_tokens": 1, "total_tokens": 2},
            },
        )


def text_output(text):
    return {
        "type": "message",
        "id": "msg_1",
        "status": "completed",
        "role": "assistant",
        "content": [{"type": "output_text", "text": text, "annotations": []}],
    }


def function_call_output(name, arguments):
    return {
        "type": "function_call",
        "id": "fc_1",
        "call_id": "call_1",
        "name": name,
        "arguments": json.dumps(arguments),
        "status": "completed",
    }


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    """Fail on any real network connection, fake the E2B sandbox, and keep telemetry off."""

    def refuse(*args, **kwargs):
        raise RuntimeError("network access attempted in an offline test")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setenv("AGNO_TELEMETRY", "false")
    monkeypatch.setenv("E2B_API_KEY", "e2b-test")
    monkeypatch.delenv("OPENAI_MODEL", raising=False)
    sandbox = FakeSandbox()
    monkeypatch.setattr("agno.tools.e2b.Sandbox.create", lambda *args, **kwargs: sandbox)
    return sandbox


@pytest.mark.parametrize("value", [None, "", "  ", "\n"])
def test_unset_or_blank_env_falls_back_to_the_replacement_model(monkeypatch, value):
    if value is not None:
        monkeypatch.setenv("OPENAI_MODEL", value)
    assert app.get_openai_model_id() == "gpt-6.1-terra"


def test_env_override_and_explicit_id(monkeypatch):
    monkeypatch.setenv("OPENAI_MODEL", " gpt-6.2-sol ")
    assert app.build_advisor_agent("sk-test", "fc-test").model.id == "gpt-6.2-sol"
    assert app.build_advisor_agent("sk-test", "fc-test", model_id="gpt-6-luna").model.id == "gpt-6-luna"


def test_advisor_uses_the_responses_api_and_no_dated_gpt5_snapshot():
    agent = app.build_advisor_agent("sk-from-sidebar", "fc-test")
    assert isinstance(agent.model, OpenAIResponses)
    assert not isinstance(agent.model, OpenAIChat)
    assert agent.model.id == "gpt-6.1-terra"
    assert agent.model.api_key == "sk-from-sidebar"
    assert agent.model._using_reasoning_model()
    assert agent.model.temperature is None


def test_firecrawl_search_arguments_match_the_installed_client(monkeypatch):
    """firecrawl-py 4.x search() has no `lang` argument; the old search_params raised TypeError."""
    from firecrawl import FirecrawlApp
    from firecrawl.v2.types import SearchData

    agent = app.build_advisor_agent("sk-test", "fc-test")
    firecrawl_tools = next(tool for tool in agent.tools if type(tool).__name__ == "FirecrawlTools")
    real_search = inspect.signature(FirecrawlApp(api_key="fc-test").search)
    sent = []

    def fake_search(query, **kwargs):
        real_search.bind(query, **kwargs)  # raises TypeError on an unknown argument
        sent.append(kwargs)
        return SearchData(web=[])

    monkeypatch.setattr(firecrawl_tools.app, "search", fake_search)
    firecrawl_tools.search_web("term life insurance United States")
    assert sent == [{"limit": 5}]


def test_get_agent_still_requires_all_three_keys():
    assert app.get_agent("", "fc", "e2b") is None
    assert app.get_agent("sk", "", "e2b") is None
    assert app.get_agent("sk", "fc", "") is None


def test_coverage_round_trip_runs_e2b_through_the_responses_endpoint(offline):
    agent = app.build_advisor_agent("sk-test", "fc-test")
    api = FakeResponsesAPI(
        [
            function_call_output("run_python_code", {"code": "print(1000000)"}),
            text_output(json.dumps(FINAL_JSON)),
        ]
    )
    agent.model.http_client = httpx.Client(transport=httpx.MockTransport(api))

    response = agent.run("Client profile JSON: {}", stream=False)

    assert app.extract_json(response.content) == FINAL_JSON
    assert offline.code_runs == ["print(1000000)"]
    assert len(api.requests) == 2
    # The prompt names only tools the agent really has.
    instructions = json.dumps(api.requests[0]["body"]["input"])
    for tool_name in ("run_python_code", "search_web", "crawl_website"):
        assert f"`{tool_name}`" in instructions
    assert "`scrape_website`" not in instructions
    for request in api.requests:
        assert request["method"] == "POST"
        assert request["path"] == "/v1/responses"
        body = request["body"]
        assert body["model"] == "gpt-6.1-terra"
        assert "temperature" not in body
        names = {tool.get("name") for tool in body.get("tools", [])}
        assert "run_python_code" in names
        assert {"search_web", "crawl_website"} <= names, names
        assert "scrape_website" not in names
    outputs = [item for item in api.requests[1]["body"]["input"] if item.get("type") == "function_call_output"]
    assert outputs and outputs[0]["call_id"] == "call_1"
    assert "1000000" in outputs[0]["output"]
