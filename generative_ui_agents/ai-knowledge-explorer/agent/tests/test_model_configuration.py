"""Offline checks for the OpenAI request settings each model receives."""

import importlib
import sys

import pytest
from langchain_core.tools import tool

from src import llm, tools


@pytest.fixture(autouse=True)
def openai_env(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-offline")
    monkeypatch.delenv("OPENAI_MODEL", raising=False)


@tool
def lookup(term: str) -> str:
    """Look up a term."""
    return term


def chat_payload(model, with_tools=False):
    """Return the Chat Completions payload langchain-openai would send."""
    messages = [("user", "hello")]
    if not with_tools:
        return model._get_request_payload(messages)
    bound = model.bind_tools([lookup])
    return bound.bound._get_request_payload(messages, **bound.kwargs)


def load_main():
    sys.modules.pop("main", None)
    return importlib.import_module("main")


def test_default_model_is_luna():
    assert llm.openai_model_name() == "gpt-6-luna"


@pytest.mark.parametrize("value", ["", "   "])
def test_blank_model_override_falls_back_to_luna(monkeypatch, value):
    monkeypatch.setenv("OPENAI_MODEL", value)
    assert llm.openai_model_name() == "gpt-6-luna"


@pytest.mark.parametrize("name", ["gpt-6-luna", "gpt-6-luna-2026-11-05", "GPT-6-Luna", " gpt-6-luna "])
def test_luna_settings_disable_reasoning_and_keep_temperature(name):
    assert llm.chat_model_settings(name, temperature=0.3) == {
        "model": name,
        "reasoning_effort": "none",
        "temperature": 0.3,
    }
    assert llm.chat_model_settings(name) == {"model": name, "reasoning_effort": "none"}


@pytest.mark.parametrize("name", ["gpt-6.2-sol", "gpt-5.6-sol", "gpt-6.1-luna", "gpt-4o", "my-gpt-6-luna"])
def test_other_models_get_neither_reasoning_override_nor_temperature(name):
    # gpt-6.2-sol rejects both reasoning_effort="none" and temperature.
    assert llm.chat_model_settings(name, temperature=0.3) == {"model": name}


def test_extraction_llm_payload_for_luna():
    payload = chat_payload(tools._get_llm())
    assert payload["model"] == "gpt-6-luna"
    assert payload["reasoning_effort"] == "none"
    assert payload["temperature"] == 0.3
    assert "reasoning" not in payload  # Chat Completions shape, not Responses


def test_extraction_llm_payload_for_reasoning_only_override(monkeypatch):
    monkeypatch.setenv("OPENAI_MODEL", "gpt-6.2-sol")
    payload = chat_payload(tools._get_llm())
    assert payload["model"] == "gpt-6.2-sol"
    assert "temperature" not in payload
    assert "reasoning_effort" not in payload


def test_agent_model_can_call_tools_on_luna():
    model = load_main().model
    assert not model._use_responses_api({})
    payload = chat_payload(model, with_tools=True)
    assert payload["model"] == "gpt-6-luna"
    assert payload["reasoning_effort"] == "none"
    assert payload["parallel_tool_calls"] is False
    assert payload["tools"][0]["function"]["name"] == "lookup"
    assert "temperature" not in payload
    assert "top_p" not in payload


def test_agent_model_honors_reasoning_only_override(monkeypatch):
    monkeypatch.setenv("OPENAI_MODEL", "gpt-6.2-sol")
    payload = chat_payload(load_main().model, with_tools=True)
    assert payload["model"] == "gpt-6.2-sol"
    assert payload["parallel_tool_calls"] is False
    assert "reasoning_effort" not in payload
    assert "temperature" not in payload
