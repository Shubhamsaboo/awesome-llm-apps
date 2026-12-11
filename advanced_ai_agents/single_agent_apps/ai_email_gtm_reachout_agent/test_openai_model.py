"""Offline checks that the outreach workflow calls a supported OpenAI model the right way.

gpt-5 shuts down on Dec 11, 2026. Its replacement, gpt-6.2-sol, only calls tools
through the Responses API. These tests run the real workflow against a fake HTTP
transport and check every request: endpoint, model id and tools.
No network access and no API key are needed.
"""

import importlib
import json
import socket
import sys
import threading

import httpx
import openai
import pytest
from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIChat, OpenAIResponses

AGENT_NAMES = ["company_finder", "contact_finder", "company_researcher", "email_creator"]
EXA_TOOLS = {"search_exa", "get_contents"}


class FakeResponsesAPI:
    """Serves POST /v1/responses with scripted texts and records each request."""

    def __init__(self, texts):
        self.texts = list(texts)
        self.requests = []
        self._lock = threading.Lock()

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content) if request.content else {}
        with self._lock:
            self.requests.append({"method": request.method, "path": request.url.path, "body": body})
            number = len(self.requests)
            text = self.texts.pop(0) if self.texts else "done"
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
                "output": [
                    {
                        "type": "message",
                        "id": f"msg_{number}",
                        "status": "completed",
                        "role": "assistant",
                        "content": [{"type": "output_text", "text": text, "annotations": []}],
                    }
                ],
                "parallel_tool_calls": True,
                "tool_choice": "auto",
                "tools": [],
                "usage": {"input_tokens": 1, "output_tokens": 1, "total_tokens": 2},
            },
        )


def tool_names(body):
    return {tool.get("name") for tool in body.get("tools", [])}


@pytest.fixture(autouse=True)
def offline(monkeypatch, tmp_path):
    """Fail on any real network connection, keep telemetry off, and keep files in tmp."""

    def refuse(*args, **kwargs):
        raise RuntimeError("network access attempted in an offline test")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setenv("AGNO_TELEMETRY", "false")
    # The app copies these into os.environ at import; monkeypatch restores them afterwards.
    monkeypatch.setenv("EXA_API_KEY", "exa-test")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    monkeypatch.delenv("OPENAI_MODEL", raising=False)
    monkeypatch.chdir(tmp_path)


def load_app():
    """Import the app fresh: its agents are class attributes built at import time."""
    sys.modules.pop("ai_email_gtm_reachout", None)
    return importlib.import_module("ai_email_gtm_reachout")


def route_openai_to(monkeypatch, api):
    original_init = openai.OpenAI.__init__

    def init_with_fake_transport(self, *args, **kwargs):
        kwargs["http_client"] = httpx.Client(transport=httpx.MockTransport(api))
        original_init(self, *args, **kwargs)

    monkeypatch.setattr(openai.OpenAI, "__init__", init_with_fake_transport)


def agents(app):
    return [getattr(app.PersonalisedEmailGenerator, name) for name in AGENT_NAMES]


@pytest.mark.parametrize("value", [None, "", "  ", "\t"])
def test_unset_or_blank_env_falls_back_to_the_replacement_model(monkeypatch, value):
    if value is not None:
        monkeypatch.setenv("OPENAI_MODEL", value)
    app = load_app()
    assert app.get_openai_model_id() == "gpt-6.2-sol"
    assert [agent.model.id for agent in agents(app)] == ["gpt-6.2-sol"] * 4


def test_env_override_reaches_all_four_agents(monkeypatch):
    monkeypatch.setenv("OPENAI_MODEL", " gpt-6.1-terra ")
    app = load_app()
    assert [agent.model.id for agent in agents(app)] == ["gpt-6.1-terra"] * 4


def test_every_agent_uses_the_responses_api():
    app = load_app()
    for agent in agents(app):
        assert isinstance(agent.model, OpenAIResponses)
        assert not isinstance(agent.model, OpenAIChat)
        assert agent.model._using_reasoning_model()
        assert agent.model.temperature is None


def test_workflow_round_trip_sends_each_agent_to_the_responses_endpoint(monkeypatch):
    app = load_app()
    api = FakeResponsesAPI(
        [
            "1. Acme Analytics, https://acme.test, Series B data platform",
            "Jane Doe, VP Marketing, jane@acme.test",
            "Acme is hiring for a growth team and launched a new product.",
            "Subject: Quick idea for Acme\nHi Jane, I noticed your new launch.",
        ]
    )
    route_openai_to(monkeypatch, api)

    workflow = app.PersonalisedEmailGenerator(
        session_id="test-email-generator", db=SqliteDb(db_file="tmp/agno_workflows.db")
    )
    config = app.OutreachConfig(
        company_category="SaaS/Technology Companies",
        target_departments=["GTM (Sales & Marketing)"],
        service_type="Software Solution",
        company_size_preference="All Sizes",
        personalization_level="Deep",
    )
    sender = {"name": "Sam", "email": "sam@example.test", "organization": "Co", "service_offered": "Data work"}

    results = list(workflow.run(config=config, sender_details=sender, num_companies=1, use_cache=False))

    emails = [result for result in results if "email" in result]
    assert len(emails) == 1
    assert emails[0]["email"].startswith("Subject: Quick idea for Acme")
    assert emails[0]["contacts"] == "Jane Doe, VP Marketing, jane@acme.test"

    assert len(api.requests) == 4, "expected one request per agent"
    for request in api.requests:
        assert request["method"] == "POST"
        assert request["path"] == "/v1/responses"
        assert request["body"]["model"] == "gpt-6.2-sol"
        assert "temperature" not in request["body"]
        assert (request["body"].get("reasoning") or {}).get("effort") != "none"

    finder, contacts, research, email = (tool_names(r["body"]) for r in api.requests)
    assert EXA_TOOLS <= finder
    assert EXA_TOOLS <= contacts
    assert EXA_TOOLS <= research
    assert email == set()
