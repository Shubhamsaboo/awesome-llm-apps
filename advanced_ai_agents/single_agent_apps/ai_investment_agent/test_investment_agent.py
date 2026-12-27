"""Verify the AgentOS app starts and uses OpenAIResponses with OPENAI_MODEL."""

import os
from unittest.mock import patch

from agno.models.openai import OpenAIResponses
from fastapi.testclient import TestClient

import investment_agent


def test_investment_agent_startup():
    assert isinstance(investment_agent.agent.model, OpenAIResponses)
    assert investment_agent.agent.model.id == investment_agent.get_openai_model()
    yfinance_tools = investment_agent.agent.tools[0]
    assert {
        "get_current_stock_price",
        "get_company_info",
        "get_historical_stock_prices",
        "get_company_news",
        "get_analyst_recommendations",
        "get_key_financial_ratios",
    }.issubset(yfinance_tools.functions)
    with patch("agno.api.os.log_os_telemetry"), TestClient(investment_agent.app) as client:
        assert client.get("/health").json()["status"] == "ok"
        assert investment_agent.agent.id in {item["id"] for item in client.get("/agents").json()}


def test_openai_model_defaults_and_override():
    with patch.dict(os.environ, {}, clear=True):
        assert investment_agent.get_openai_model() == "gpt-6-luna"
    with patch.dict(os.environ, {"OPENAI_MODEL": "  \t "}, clear=True):
        assert investment_agent.get_openai_model() == "gpt-6-luna"
    with patch.dict(os.environ, {"OPENAI_MODEL": " gpt-custom "}, clear=True):
        assert investment_agent.get_openai_model() == "gpt-custom"
