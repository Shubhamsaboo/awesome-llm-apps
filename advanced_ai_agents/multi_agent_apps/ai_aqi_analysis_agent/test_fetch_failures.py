import importlib
from unittest.mock import Mock

import pytest


@pytest.fixture(params=["streamlit", "gradio"])
def frontend(request, monkeypatch):
    module = importlib.import_module(f"ai_aqi_analysis_agent_{request.param}")
    crawler = Mock()
    monkeypatch.setattr(module, "FirecrawlApp", lambda **_kwargs: crawler)
    health = Mock()
    health.return_value.get_recommendations.return_value = "analysis"
    monkeypatch.setattr(module, "HealthRecommendationAgent", health)
    return request.param, module, crawler, health


def analyze(frontend):
    name, module, _, _ = frontend
    if name == "gradio":
        return module.analyze_conditions("City", "State", "Country", "", "walk", "key", "key")
    return module.analyze_conditions(
        module.UserInput("City", "State", "Country", "", "walk"),
        {"firecrawl": "key", "openai": "key"})


@pytest.mark.parametrize("failure", [
    RuntimeError("service unavailable"),
    {"success": False, "data": {}, "status": "failed", "expiresAt": "later"},
    {"unexpected": "response"},
])
def test_fetch_failure_never_becomes_zero_measurements(frontend, failure):
    name, module, crawler, health = frontend
    if isinstance(failure, Exception):
        crawler.extract.side_effect = failure
    else:
        crawler.extract.return_value = failure
    with pytest.raises(RuntimeError, match="Error fetching AQI data"):
        module.AQIAnalyzer("key").fetch_aqi_data("City", "State", "Country")
    if name == "streamlit":
        with pytest.raises(RuntimeError, match="Error fetching AQI data"):
            analyze(frontend)
    else:
        data, recommendation, error, warning = analyze(frontend)
        assert data == ""
        assert recommendation == "Analysis failed"
        assert "Error fetching AQI data" in error
        assert warning == ""
    health.assert_not_called()


def test_real_zero_measurements_are_forwarded_unchanged(frontend):
    _, _, crawler, health = frontend
    measured = dict.fromkeys(["aqi", "temperature", "humidity", "wind_speed", "pm25", "pm10", "co"], 0.0)
    crawler.extract.return_value = {
        "success": True, "data": measured, "status": "completed", "expiresAt": "later"}
    analyze(frontend)
    health.assert_called_once()
    health.return_value.get_recommendations.assert_called_once()
    assert health.return_value.get_recommendations.call_args.args[0] == measured
