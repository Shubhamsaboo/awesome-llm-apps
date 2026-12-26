"""Exercise both provider stacks without a network connection."""

from types import SimpleNamespace
from unittest.mock import patch

import pytest

import ai_real_estate_agent_team as cloud
import local_ai_real_estate_agent_team as local


@pytest.mark.parametrize("app", [cloud, local])
def test_property_analysis(app):
    config = {"google_api_key": "offline"} if app is cloud else {}
    search = app.DirectFirecrawlAgent(firecrawl_api_key="fc-offline", **config)
    assert isinstance(search.agent.model, cloud.Gemini if app is cloud else local.Ollama)
    listing = {"address": "1 Example Lane", "price": "$200,000"}

    # Keep the real Firecrawl client and Agno agent constructors.
    with (
        patch.object(app, "FirecrawlApp", return_value=search.firecrawl),
        patch.object(search.firecrawl, "extract", autospec=True,
                     return_value=SimpleNamespace(success=True, data={"properties": [listing]})),
        patch.object(app.Agent, "run", side_effect=[
            SimpleNamespace(content="Market summary"),
            SimpleNamespace(content="Valuation"),
        ]),
    ):
        report = app.run_sequential_analysis(
            city="Austin", state="TX", user_criteria={}, selected_websites=["Zillow"],
            firecrawl_api_key="fc-offline", update_callback=lambda *args: None, **config,
        )
    assert report["properties"] == [listing]
    assert report["market_analysis"] == "Market summary"
    assert report["property_valuations"] == "Valuation"
