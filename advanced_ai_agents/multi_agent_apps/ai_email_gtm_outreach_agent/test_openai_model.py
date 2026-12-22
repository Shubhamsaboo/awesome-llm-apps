"""Offline checks that the outreach agents call a supported OpenAI model the right way.

gpt-5 shuts down on Dec 11, 2026. Its replacement, gpt-6.2-sol, only calls tools
through the Responses API. These tests run the real agno agents against a fake
HTTP transport and check every request: endpoint, model id and tools.
No network access and no API key are needed.
"""

import json
import socket
import threading

import httpx
import openai
import pytest
from agno.models.openai import OpenAIResponses

import ai_email_gtm_outreach_agent as app


MEMORY_TOOLS = {"add_memory", "update_memory", "delete_memory"}


class FakeResponsesAPI:
    """Serves POST /v1/responses and records each request.

    Agent requests get the scripted texts in order. Memory manager requests, which
    agno sends from a background thread while the agent runs, are told by their
    tools and get a fixed reply, so the order of the two never matters.
    """

    def __init__(self, texts):
        self.texts = list(texts)
        self.requests = []
        self._lock = threading.Lock()

    @property
    def agent_requests(self):
        return [r for r in self.requests if not (tool_names(r["body"]) & MEMORY_TOOLS)]

    @property
    def memory_requests(self):
        return [r for r in self.requests if tool_names(r["body"]) & MEMORY_TOOLS]

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content) if request.content else {}
        with self._lock:
            self.requests.append({"method": request.method, "path": request.url.path, "body": body})
            number = len(self.requests)
            if tool_names(body) & MEMORY_TOOLS:
                text = "No new memories."
            else:
                text = self.texts.pop(0) if self.texts else "{}"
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
    names = set()
    for tool in body.get("tools", []):
        names.add(tool.get("name") or (tool.get("function") or {}).get("name"))
    return names


def route_openai_to(monkeypatch, api):
    """Send every OpenAI client built during the test to the fake API.

    agno's memory manager deep-copies the agent's model for each call, and the copy
    drops any http_client set on the model, so routing has to happen where the
    OpenAI client itself is built.
    """
    original_init = openai.OpenAI.__init__

    def init_with_fake_transport(self, *args, **kwargs):
        kwargs["http_client"] = httpx.Client(transport=httpx.MockTransport(api))
        original_init(self, *args, **kwargs)

    monkeypatch.setattr(openai.OpenAI, "__init__", init_with_fake_transport)


@pytest.fixture(autouse=True)
def offline(monkeypatch, tmp_path):
    """Fail on any real network connection, keep telemetry off, and keep the SQLite file in tmp."""

    def refuse(*args, **kwargs):
        raise RuntimeError("network access attempted in an offline test")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setenv("AGNO_TELEMETRY", "false")
    monkeypatch.setenv("EXA_API_KEY", "exa-test")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    monkeypatch.delenv("OPENAI_MODEL", raising=False)
    monkeypatch.chdir(tmp_path)


GPT6_AGENT_FACTORIES = [
    app.create_company_finder_agent,
    app.create_contact_finder_agent,
    app.create_research_agent,
    lambda: app.create_email_writer_agent("Cold"),
]


@pytest.mark.parametrize("value", [None, "", "   ", "\n"])
def test_unset_or_blank_env_falls_back_to_the_replacement_model(monkeypatch, value):
    if value is not None:
        monkeypatch.setenv("OPENAI_MODEL", value)
    assert app.get_openai_model_id() == "gpt-6.2-sol"


def test_env_override_reaches_every_gpt6_agent(monkeypatch):
    monkeypatch.setenv("OPENAI_MODEL", " gpt-6.1-terra ")
    for factory in GPT6_AGENT_FACTORIES:
        assert factory().model.id == "gpt-6.1-terra"


@pytest.mark.parametrize("factory", GPT6_AGENT_FACTORIES)
def test_gpt6_agents_use_responses_api_and_agno3_memory_flag(factory):
    agent = factory()
    assert isinstance(agent.model, OpenAIResponses)
    assert agent.model.id == "gpt-6.2-sol"
    assert agent.model._using_reasoning_model()
    assert agent.model.temperature is None
    # agno 3.x removed enable_user_memories; update_memory_on_run replaced it.
    assert agent.update_memory_on_run is True


def assert_all_requests_use_responses(api, model_id="gpt-6.2-sol"):
    assert api.requests, "the agent sent no request"
    for request in api.requests:
        assert request["method"] == "POST"
        assert request["path"] == "/v1/responses"
        assert request["body"]["model"] == model_id
        assert "temperature" not in request["body"]
        assert (request["body"].get("reasoning") or {}).get("effort") != "none"


def test_company_finder_round_trip_sends_exa_tools_to_responses_endpoint(monkeypatch):
    agent = app.create_company_finder_agent()
    companies_json = json.dumps(
        {"companies": [{"name": "Acme", "website": "https://acme.test", "why_fit": "Fits."}]}
    )
    api = FakeResponsesAPI([companies_json])
    route_openai_to(monkeypatch, api)

    companies = app.run_company_finder(agent, "Fintech in Europe", "Fraud API", max_companies=1)

    assert companies == [{"name": "Acme", "website": "https://acme.test", "why_fit": "Fits."}]
    assert_all_requests_use_responses(api)
    assert len(api.agent_requests) == 1
    assert {"search_exa", "get_contents"} <= tool_names(api.agent_requests[0]["body"])
    assert len(api.memory_requests) >= 1


def test_email_writer_memory_update_also_uses_responses_endpoint(monkeypatch):
    """The writer has no tools of its own, but its memory manager does, on the same model."""
    agent = app.create_email_writer_agent("Professional")
    emails_json = json.dumps(
        {"emails": [{"company": "Acme", "contact": "Ana", "subject": "Hi", "body": "Hello"}]}
    )
    api = FakeResponsesAPI([emails_json])
    route_openai_to(monkeypatch, api)

    emails = app.run_email_writer(agent, [{"name": "Acme"}], [], "Fraud API", "Sam", "Co", None)

    assert emails == [{"company": "Acme", "contact": "Ana", "subject": "Hi", "body": "Hello"}]
    assert_all_requests_use_responses(api)
    assert len(api.agent_requests) == 1
    assert tool_names(api.agent_requests[0]["body"]) == set()
    assert len(api.memory_requests) >= 1
    assert tool_names(api.memory_requests[0]["body"]) == MEMORY_TOOLS


def test_research_can_be_reused_for_new_drafts(monkeypatch):
    company = {"name": "Acme"}
    contacts = dict(company, contacts=[{"full_name": "Bea"}])
    insights = dict(company, insights=["New location"])
    replies = [json.dumps({"companies": [item]}) for item in (company, contacts, insights)]
    api = FakeResponsesAPI(replies * 3)
    route_openai_to(monkeypatch, api)
    cache = {}

    def search(count, reuse=True):
        return app.research_targets("Retail", "Inventory", count, cache, lambda *_: None, reuse)

    assert search(1) == ([company], [contacts], [insights])
    assert search(1) == ([company], [contacts], [insights])
    assert len(api.agent_requests) == 3
    search(2)
    assert len(api.agent_requests) == 6
    search(2, reuse=False)
    assert len(api.agent_requests) == 9
    assert_all_requests_use_responses(api)
