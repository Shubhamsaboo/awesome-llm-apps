"""Cloud AI Real Estate Agent Team powered by Google Gemini and Firecrawl."""

from __future__ import annotations

import os
from typing import Any, Callable

from agno.models.google import Gemini
from dotenv import load_dotenv
from firecrawl import FirecrawlApp

from real_estate_core import render_app, run_property_analysis

load_dotenv()

DEFAULT_GEMINI_MODEL = "gemini-helium"


def get_gemini_model() -> str:
    return (os.getenv("GEMINI_MODEL") or "").strip() or DEFAULT_GEMINI_MODEL


def build_model(google_api_key: str) -> Gemini:
    return Gemini(id=get_gemini_model(), api_key=google_api_key)


def run_sequential_analysis(
    city: str,
    state: str,
    user_criteria: dict[str, Any],
    selected_websites: list[str],
    firecrawl_api_key: str,
    google_api_key: str,
    update_callback: Callable[[float, str], None],
) -> dict[str, Any]:
    return run_property_analysis(
        llm=build_model(google_api_key),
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
        title="🏠 AI Real Estate Agent Team",
        caption="Extract live property listings with Firecrawl and analyze them with Gemini.",
        require_google_key=True,
        build_llm=build_model,
        model_label=get_gemini_model(),
    )


if __name__ == "__main__":
    main()
