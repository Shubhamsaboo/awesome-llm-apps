import copy
import json
from types import SimpleNamespace

import pytest

from state import Metric
from tools import add_pinned_metrics, update_pinned_metrics


def metric(identifier="revenue"):
    return {"id": identifier, "title": "Revenue", "value": "$125"}


@pytest.mark.parametrize("operation", [add_pinned_metrics, update_pinned_metrics])
def test_model_arguments_become_detached_json_state(operation):
    argument = Metric(**metric())
    context = SimpleNamespace(state={"pinnedMetrics": []})
    assert operation(context, [argument])["status"] == "success"
    assert json.loads(json.dumps(context.state))["pinnedMetrics"][0]["id"] == "revenue"
    argument.value = "$999"
    assert context.state["pinnedMetrics"][0]["value"] == "$125"


@pytest.mark.parametrize("operation", [add_pinned_metrics, update_pinned_metrics])
def test_duplicate_batch_is_rejected_atomically(operation):
    context = SimpleNamespace(state={"pinnedMetrics": [metric("original")]})
    before = copy.deepcopy(context.state)
    result = operation(context, [metric(), metric()])
    assert result["status"] == "error"
    assert context.state == before


def test_append_cannot_duplicate_an_existing_identity():
    context = SimpleNamespace(state={"pinnedMetrics": [metric()]})
    before = copy.deepcopy(context.state)
    assert add_pinned_metrics(context, [metric()])["status"] == "error"
    assert context.state == before


def test_update_can_remove_metrics_and_reuse_existing_identity():
    context = SimpleNamespace(state={"pinnedMetrics": [metric(), metric("cost")]})
    changed = {**metric(), "value": "$150"}
    assert update_pinned_metrics(context, [changed])["status"] == "success"
    assert len(context.state["pinnedMetrics"]) == 1
    assert context.state["pinnedMetrics"][0]["value"] == "$150"
    assert update_pinned_metrics(context, [])["status"] == "success"
    assert context.state["pinnedMetrics"] == []


def test_invalid_replacement_keeps_current_dashboard():
    context = SimpleNamespace(state={"pinnedMetrics": [metric()]})
    before = copy.deepcopy(context.state)
    assert update_pinned_metrics(context, [{"id": "missing-fields"}])["status"] == "error"
    assert context.state == before


@pytest.mark.parametrize("operation", [add_pinned_metrics, update_pinned_metrics])
def test_existing_metric_icon_survives_state_validation(operation):
    existing = {**metric(), "icon": "users"}
    context = SimpleNamespace(state={"pinnedMetrics": [existing]})
    incoming = [metric("cost")] if operation is add_pinned_metrics else [existing]

    assert operation(context, incoming)["status"] == "success"

    saved = json.loads(json.dumps(context.state))["pinnedMetrics"]
    assert saved[0]["id"] == "revenue"
    assert saved[0]["icon"] == "users"
