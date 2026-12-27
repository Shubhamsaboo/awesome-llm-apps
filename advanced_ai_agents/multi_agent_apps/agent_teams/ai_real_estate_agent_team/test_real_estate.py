"""Exercise both cloud (Gemini) and local (Ollama) property analysis stacks offline."""

import os
from types import SimpleNamespace
from unittest.mock import patch

from agno.models.google import Gemini
from agno.models.ollama import Ollama
from agno.run.base import RunStatus
import pytest

import ai_real_estate_agent_team as cloud
import local_ai_real_estate_agent_team as local
import real_estate_core as core


def test_model_defaults_and_overrides():
    with patch.dict(os.environ, {}, clear=True):
        assert cloud.get_gemini_model() == "gemini-helium"
        assert local.get_ollama_model() == "gpt-oss:20b"
    with patch.dict(os.environ, {"GEMINI_MODEL": "   ", "OLLAMA_MODEL": "  "}, clear=True):
        assert cloud.get_gemini_model() == "gemini-helium"
        assert local.get_ollama_model() == "gpt-oss:20b"
    with patch.dict(
        os.environ,
        {"GEMINI_MODEL": " gemini-4-neon ", "OLLAMA_MODEL": " qwen3:14b "},
        clear=True,
    ):
        assert cloud.get_gemini_model() == "gemini-4-neon"
        assert local.get_ollama_model() == "qwen3:14b"


@pytest.mark.parametrize("app, expected_model", [(cloud, Gemini), (local, Ollama)])
def test_property_analysis(app, expected_model):
    model = app.build_model("offline-key") if app is cloud else app.build_model()
    assert isinstance(model, expected_model)

    listing = {"address": "1 Example Lane", "price": "$200,000"}
    fake_firecrawl = app.FirecrawlApp(api_key="fc-offline")
    kwargs = {"google_api_key": "offline-key"} if app is cloud else {}

    with (
        patch.object(app, "FirecrawlApp", return_value=fake_firecrawl),
        patch.object(
            fake_firecrawl,
            "extract",
            autospec=True,
            return_value=SimpleNamespace(success=True, data={"properties": [listing]}),
        ),
        patch.object(
            core.Agent,
            "run",
            side_effect=[
                SimpleNamespace(status=RunStatus.completed, content="Market summary"),
                SimpleNamespace(status=RunStatus.completed, content="Valuation"),
            ],
        ),
    ):
        report = app.run_sequential_analysis(
            city="Austin",
            state="TX",
            user_criteria={},
            selected_websites=["Zillow"],
            firecrawl_api_key="fc-offline",
            update_callback=lambda *args: None,
            **kwargs,
        )

    assert report["properties"] == [listing]
    assert report["market_analysis"] == "Market summary"
    assert report["property_valuations"] == "Valuation"


def test_failed_agent_run_raises_clear_error():
    listing = {"address": "1 Example Lane", "price": "$200,000"}
    fake_firecrawl = cloud.FirecrawlApp(api_key="fc-offline")

    with (
        patch.object(cloud, "FirecrawlApp", return_value=fake_firecrawl),
        patch.object(
            fake_firecrawl,
            "extract",
            autospec=True,
            return_value=SimpleNamespace(success=True, data={"properties": [listing]}),
        ),
        patch.object(
            core.Agent,
            "run",
            return_value=SimpleNamespace(status=RunStatus.error, content="quota exceeded"),
        ),
        pytest.raises(RuntimeError, match="quota exceeded"),
    ):
        cloud.run_sequential_analysis(
            city="Austin",
            state="TX",
            user_criteria={},
            selected_websites=["Zillow"],
            firecrawl_api_key="fc-offline",
            google_api_key="offline-key",
            update_callback=lambda *args: None,
        )
