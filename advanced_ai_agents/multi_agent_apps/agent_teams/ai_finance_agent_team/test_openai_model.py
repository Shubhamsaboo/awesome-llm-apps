"""Offline request-level checks for the finance agents' OpenAI model."""

import importlib.util
import json
import socket
from pathlib import Path

import httpx
import openai
import pytest
from fastapi import FastAPI


APP_PATH = Path(__file__).with_name("finance_agent_team.py")


def _load_app(monkeypatch, module_name="finance_agent_team_test"):
    """Import the app after the test has moved into its temporary directory."""
    spec = importlib.util.spec_from_file_location(module_name, APP_PATH)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def app(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("AGNO_TELEMETRY", "false")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    monkeypatch.delenv("OPENAI_MODEL", raising=False)
    module = _load_app(monkeypatch)
    yield module
    assert not (Path(__file__).parent / "agents.db").exists()


def tool_names(body):
    return {tool.get("name") or (tool.get("function") or {}).get("name") for tool in body.get("tools", [])}


class FakeResponsesAPI:
    def __init__(self, outputs):
        self.outputs = list(outputs)
        self.requests = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content) if request.content else {}
        self.requests.append({"method": request.method, "path": request.url.path, "body": body})
        output = self.outputs.pop(0)
        return httpx.Response(
            200,
            json={
                "id": f"resp_{len(self.requests)}",
                "object": "response",
                "created_at": 0,
                "status": "completed",
                "model": body.get("model"),
                "output": output,
                "parallel_tool_calls": True,
                "tool_choice": "auto",
                "tools": [],
                "usage": {"input_tokens": 1, "output_tokens": 1, "total_tokens": 2},
            },
        )


def text_output(text):
    return [
        {
            "type": "message",
            "id": "msg_1",
            "status": "completed",
            "role": "assistant",
            "content": [{"type": "output_text", "text": text, "annotations": []}],
        }
    ]


def function_output(name, arguments):
    return [
        {
            "type": "function_call",
            "id": "fc_1",
            "call_id": "call_1",
            "name": name,
            "arguments": json.dumps(arguments),
            "status": "completed",
        }
    ]


def route_openai_to(monkeypatch, api):
    original_init = openai.OpenAI.__init__

    def init_with_fake_transport(self, *args, **kwargs):
        kwargs["http_client"] = httpx.Client(transport=httpx.MockTransport(api))
        original_init(self, *args, **kwargs)

    monkeypatch.setattr(openai.OpenAI, "__init__", init_with_fake_transport)

    def refuse(*args, **kwargs):
        raise RuntimeError("network access attempted in an offline test")

    monkeypatch.setattr(socket.socket, "connect", refuse)


def assert_supported_requests(api):
    assert api.requests
    for request in api.requests:
        body = request["body"]
        assert request["method"] == "POST"
        assert request["path"] == "/v1/responses"
        assert body["model"] == "gpt-6-luna"
        assert body.get("tools")
        assert "temperature" not in body
        assert "top_p" not in body
        assert "effort" not in (body.get("reasoning") or {})


@pytest.mark.parametrize("value", [None, "", "   ", "\n"])
def test_unset_or_blank_model_falls_back(app, monkeypatch, value):
    if value is None:
        monkeypatch.delenv("OPENAI_MODEL", raising=False)
    else:
        monkeypatch.setenv("OPENAI_MODEL", value)
    assert app.get_openai_model_id() == "gpt-6-luna"


def test_model_override_reaches_every_model(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("AGNO_TELEMETRY", "false")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    monkeypatch.setenv("OPENAI_MODEL", " gpt-6.1-terra ")
    app = _load_app(monkeypatch, "finance_agent_team_override_test")
    assert [app.web_agent.model.id, app.finance_agent.model.id, app.agent_team.model.id] == [
        "gpt-6.1-terra",
        "gpt-6.1-terra",
        "gpt-6.1-terra",
    ]


def test_all_models_use_responses_without_conflicting_defaults(app):
    from agno.models.openai import OpenAIResponses

    for model in (app.web_agent.model, app.finance_agent.model, app.agent_team.model):
        assert isinstance(model, OpenAIResponses)
        assert model.id == "gpt-6-luna"
        assert model.temperature is None
        assert model.top_p is None
        assert model.reasoning_effort is None

    assert isinstance(app.app, FastAPI)
    assert set(app.finance_agent.tools[0].functions) == {
        "get_current_stock_price",
        "get_analyst_recommendations",
        "get_company_info",
        "get_company_news",
    }


@pytest.mark.parametrize(
    ("target", "expected_tool"),
    [("web_agent", "web_search"), ("agent_team", "delegate_task_to_member")],
)
def test_agent_and_team_send_their_tools_to_responses(app, monkeypatch, target, expected_tool):
    api = FakeResponsesAPI([text_output("Done.")])
    route_openai_to(monkeypatch, api)

    getattr(app, target).run("Give a short answer.")

    assert_supported_requests(api)
    assert len(api.requests) == 1
    assert expected_tool in tool_names(api.requests[0]["body"])


def test_finance_member_completes_a_stubbed_tool_round_trip(app, monkeypatch):
    calls = []

    def fake_price(symbol: str) -> str:
        calls.append(symbol)
        return "123.4500"

    toolkit = app.finance_agent.tools[0]
    toolkit.functions["get_current_stock_price"].entrypoint = fake_price
    api = FakeResponsesAPI(
        [
            function_output("get_current_stock_price", {"symbol": "AAPL"}),
            text_output("AAPL is 123.4500."),
        ]
    )
    route_openai_to(monkeypatch, api)

    result = app.finance_agent.run("What is the current AAPL price?")

    assert calls == ["AAPL"]
    assert result.content == "AAPL is 123.4500."
    assert_supported_requests(api)
    assert len(api.requests) == 2
    assert "get_current_stock_price" in tool_names(api.requests[0]["body"])
    assert "get_current_stock_price" in tool_names(api.requests[1]["body"])
    assert any(item.get("type") == "function_call_output" for item in api.requests[1]["body"]["input"])
