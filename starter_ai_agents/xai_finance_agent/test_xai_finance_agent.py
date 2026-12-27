"""Verify the AgentOS app starts and resolves XAI_MODEL without credentials."""

import os
from unittest.mock import patch

from fastapi.testclient import TestClient

import xai_finance_agent as finance


def test_xai_finance_agent_startup():
    yfinance_tools = finance.agent.tools[1]
    assert {
        "get_current_stock_price",
        "get_key_financial_ratios",
        "get_analyst_recommendations",
    }.issubset(yfinance_tools.functions)
    with patch("agno.api.os.log_os_telemetry"), TestClient(finance.app) as client:
        assert client.get("/health").json()["status"] == "ok"
        assert finance.agent.id in {item["id"] for item in client.get("/agents").json()}


def test_xai_model_defaults_and_override():
    with patch.dict(os.environ, {}, clear=True):
        assert finance.get_xai_model() == "grok-4.7"
    with patch.dict(os.environ, {"XAI_MODEL": "   "}, clear=True):
        assert finance.get_xai_model() == "grok-4.7"
    with patch.dict(os.environ, {"XAI_MODEL": " grok-custom "}, clear=True):
        assert finance.get_xai_model() == "grok-custom"
