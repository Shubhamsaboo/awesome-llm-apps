from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest
import streamlit

# Keep the interactive entry point from stopping import at the empty-key screen.
with patch.object(streamlit, "stop"):
    import research_planner_executor_agent as app


@pytest.fixture
def clock(monkeypatch):
    now = [0.0]
    sleeps = []

    def sleep(seconds):
        sleeps.append(seconds)
        now[0] += seconds

    monkeypatch.setattr(app.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(app.time, "sleep", sleep)
    monkeypatch.setattr(app.st, "progress", Mock())
    monkeypatch.setattr(app.st, "empty", Mock())
    return now, sleeps


@pytest.mark.parametrize("status", ["failed", "cancelled", "requires_action"])
def test_non_success_states_do_not_become_research_results(clock, status):
    client = SimpleNamespace(interactions=SimpleNamespace(get=Mock(
        return_value=SimpleNamespace(status=status))))
    with pytest.raises(RuntimeError, match=status):
        app.wait_for_completion(client, "research-id")
    client.interactions.get.assert_called_once_with("research-id")
    assert clock[1] == []


def test_timeout_counts_request_duration_and_never_returns_incomplete_result(clock):
    now, sleeps = clock

    def get(_iid):
        now[0] += 4
        return SimpleNamespace(status="in_progress")

    client = SimpleNamespace(interactions=SimpleNamespace(get=Mock(side_effect=get)))
    with pytest.raises(TimeoutError, match="research-id"):
        app.wait_for_completion(client, "research-id", timeout=5)
    assert client.interactions.get.call_count == 1
    assert sleeps == [1]


def test_completed_result_is_returned_without_an_extra_poll(clock):
    complete = SimpleNamespace(status="completed", outputs=["result"])
    client = SimpleNamespace(interactions=SimpleNamespace(get=Mock(
        side_effect=[SimpleNamespace(status="in_progress"), complete])))
    assert app.wait_for_completion(client, "research-id", timeout=10) is complete
    assert client.interactions.get.call_count == 2
    assert clock[1] == [3]


@pytest.mark.parametrize("timeout", [0, -1, float("nan"), float("inf"), -float("inf")])
def test_invalid_timeout_does_not_poll(clock, timeout):
    client = SimpleNamespace(interactions=SimpleNamespace(get=Mock()))
    with pytest.raises(ValueError, match="positive"):
        app.wait_for_completion(client, "research-id", timeout=timeout)
    client.interactions.get.assert_not_called()
