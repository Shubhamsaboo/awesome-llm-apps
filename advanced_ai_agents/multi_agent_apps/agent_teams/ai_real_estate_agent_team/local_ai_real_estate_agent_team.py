"""Local AI Real Estate Agent Team powered by Ollama and Firecrawl."""

from __future__ import annotations

import os
from typing import Any, Callable

from agno.models.ollama import Ollama
from dotenv import load_dotenv
from firecrawl import FirecrawlApp

from real_estate_core import render_app, run_property_analysis

load_dotenv()

DEFAULT_OLLAMA_MODEL = "gpt-oss:20b"


def get_ollama_model() -> str:
    return (os.getenv("OLLAMA_MODEL") or "").strip() or DEFAULT_OLLAMA_MODEL


def build_model(_google_api_key: str = "") -> Ollama:
    return Ollama(id=get_ollama_model())


def run_sequential_analysis(
    city: str,
    state: str,
    user_criteria: dict[str, Any],
    selected_websites: list[str],
    firecrawl_api_key: str,
    update_callback: Callable[[float, str], None],
) -> dict[str, Any]:
    return run_property_analysis(
        llm=build_model(),
        firecrawl_api_key=firecrawl_api_key,
        city=city,
        state=state,
        user_criteria=user_criteria,
        selected_websites=selected_websites,
        on_progress=update_callback,
        firecrawl_factory=FirecrawlApp,
    )


def main() -> None:
    render_app(
        title="🏠 Local AI Real Estate Agent Team",
        caption="Extract live property listings with Firecrawl and analyze them locally with Ollama.",
        require_google_key=False,
        build_llm=build_model,
        model_label=get_ollama_model(),
    )


if __name__ == "__main__":
    main()
