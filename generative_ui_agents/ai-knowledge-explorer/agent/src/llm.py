"""OpenAI chat model configuration shared by the agent and its tools."""

import os
from typing import Any

from langchain_openai import ChatOpenAI

DEFAULT_OPENAI_MODEL = "gpt-6-luna"


def openai_model_name() -> str:
    return os.environ.get("OPENAI_MODEL", "").strip() or DEFAULT_OPENAI_MODEL


def chat_model_settings(model_name: str, temperature: float | None = None) -> dict[str, Any]:
    """Return ChatOpenAI settings that the given model accepts on Chat Completions.

    GPT-6 Luna reasons at ``medium`` by default. With reasoning enabled it rejects
    ``temperature`` and, on Chat Completions, function calling, so Luna runs with
    ``reasoning_effort="none"``. Other models keep their API defaults: some (for
    example ``gpt-6.2-sol``) reject ``none`` and reject ``temperature`` as well.
    """
    settings: dict[str, Any] = {"model": model_name}
    if model_name.strip().lower().startswith("gpt-6-luna"):
        settings["reasoning_effort"] = "none"
        if temperature is not None:
            settings["temperature"] = temperature
    return settings


def build_chat_model(temperature: float | None = None, **kwargs: Any) -> ChatOpenAI:
    return ChatOpenAI(**chat_model_settings(openai_model_name(), temperature), **kwargs)
