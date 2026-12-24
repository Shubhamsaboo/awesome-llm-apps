"""Verify the AgentOS app starts without provider credentials."""

from unittest.mock import patch

from fastapi.testclient import TestClient

from xai_finance_agent import agent, app


def test_xai_finance_agent_startup():
    with patch("agno.api.os.log_os_telemetry"), TestClient(app) as client:
        assert client.get("/health").json()["status"] == "ok"
        assert agent.id in {item["id"] for item in client.get("/agents").json()}
