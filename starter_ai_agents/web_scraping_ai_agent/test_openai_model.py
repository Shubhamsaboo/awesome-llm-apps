"""Offline checks that the scraper sends a supported OpenAI model to scrapegraphai.

gpt-5 shuts down on Dec 11, 2026, and OpenAI recommends gpt-6.2-sol in its place.
scrapegraphai 1.76 has no gpt-6 entries in its model table, so the app passes a
ready ChatOpenAI and a token budget instead of a bare model name. These tests
run a real SmartScraperGraph on a local HTML page against a fake HTTP transport.
No network access or API key is needed.
"""

import json
import socket
import threading

import httpx
import openai
import pytest
from langchain_openai import ChatOpenAI
from scrapegraphai.graphs import SmartScraperGraph

import ai_scrapper as app

PAGE = "<html><body><h1>Acme Widgets</h1><p>Price: $19</p></body></html>"


class FakeOpenAI:
    """Answers OpenAI chat completions with a JSON answer and records each request."""

    def __init__(self, answer):
        self.answer = answer
        self.requests = []
        self._lock = threading.Lock()

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content) if request.content else {}
        with self._lock:
            self.requests.append({"method": request.method, "path": request.url.path, "body": body})
        if request.method != "POST" or request.url.path != "/v1/chat/completions":
            return httpx.Response(404, json={"error": {"message": "unexpected endpoint", "type": "invalid_request_error"}})
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl_1",
                "object": "chat.completion",
                "created": 0,
                "model": body.get("model"),
                "choices": [
                    {"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": self.answer}}
                ],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
            },
        )


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    """Fail on any real network connection.

    scrapegraphai counts tokens with tiktoken, which downloads its encoding file on
    first use, so the tests count words instead. Chunking is not under test here.
    """

    def refuse(*args, **kwargs):
        raise RuntimeError("network access attempted in an offline test")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr("scrapegraphai.utils.tokenizer.num_tokens_openai", lambda text: len(text.split()))
    monkeypatch.delenv("OPENAI_MODEL", raising=False)


def route_openai_to(monkeypatch, api):
    original_init = openai.OpenAI.__init__

    def init_with_fake_transport(self, *args, **kwargs):
        kwargs["http_client"] = httpx.Client(transport=httpx.MockTransport(api))
        original_init(self, *args, **kwargs)

    monkeypatch.setattr(openai.OpenAI, "__init__", init_with_fake_transport)


def scrape(monkeypatch, model, api):
    route_openai_to(monkeypatch, api)
    config = app.build_graph_config("sk-test", model)
    graph = SmartScraperGraph(prompt="What is the product price?", source=PAGE, config=config)
    return graph, graph.run()


@pytest.mark.parametrize("value", [None, "", "  ", "\n"])
def test_unset_or_blank_env_offers_the_replacement_model_first(monkeypatch, value):
    if value is not None:
        monkeypatch.setenv("OPENAI_MODEL", value)
    assert app.get_model_options() == ["gpt-6.2-sol", "gpt-4o"]


def test_no_retired_model_is_offered():
    retired = {"gpt-5", "gpt-5-mini", "gpt-5-nano", "gpt-5-pro", "o3", "o3-pro"}
    assert not retired & set(app.get_model_options())


def test_env_override_comes_first_without_duplicates(monkeypatch):
    monkeypatch.setenv("OPENAI_MODEL", " gpt-6.1-terra ")
    assert app.get_model_options() == ["gpt-6.1-terra", "gpt-4o"]
    monkeypatch.setenv("OPENAI_MODEL", "gpt-4o")
    assert app.get_model_options() == ["gpt-4o"]


@pytest.mark.parametrize(
    "model, tokens",
    [("gpt-6.2-sol", 200_000), ("gpt-6.1-terra", 200_000), ("gpt-4o", 128_000), ("gpt-6-luna", 8_192)],
)
def test_graph_config_passes_a_chat_model_and_a_token_budget(model, tokens):
    llm = app.build_graph_config("sk-test", model)["llm"]
    assert set(llm) == {"model_instance", "model_tokens"}
    assert isinstance(llm["model_instance"], ChatOpenAI)
    assert llm["model_instance"].model_name == model
    assert llm["model_instance"].openai_api_key.get_secret_value() == "sk-test"
    assert llm["model_instance"].temperature is None
    assert llm["model_tokens"] == tokens


def test_scrape_sends_the_default_model_to_chat_completions_without_tools_or_temperature(monkeypatch):
    api = FakeOpenAI(json.dumps({"content": "$19"}))
    graph, result = scrape(monkeypatch, app.get_openai_model_id(), api)

    assert result == {"content": "$19"}
    assert graph.model_token == 200_000
    assert len(api.requests) == 1
    request = api.requests[0]
    assert request["method"] == "POST"
    assert request["path"] == "/v1/chat/completions"
    body = request["body"]
    assert body["model"] == "gpt-6.2-sol"
    # gpt-6.2-sol needs the Responses API only for tools; the scraper sends none.
    assert "tools" not in body
    assert "temperature" not in body
    assert body.get("reasoning_effort") != "none"
    # scrapegraphai's own model_tokens option would land here and make the SDK raise.
    assert "model_tokens" not in body
    assert "Acme Widgets" in json.dumps(body["messages"])


def test_gpt_4o_choice_still_works(monkeypatch):
    api = FakeOpenAI(json.dumps({"content": "$19"}))
    graph, result = scrape(monkeypatch, "gpt-4o", api)
    assert result == {"content": "$19"}
    assert graph.model_token == 128_000
    assert api.requests[0]["body"]["model"] == "gpt-4o"
