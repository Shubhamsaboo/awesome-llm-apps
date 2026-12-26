import base64
import json
import os
from unittest.mock import patch

from fastapi.testclient import TestClient

from always_on_hn_briefing_agent.scheduler_api import app, run_scheduled_scout


def test_scheduled_scout_defaults_to_dry_run():
    result = run_scheduled_scout({"top_n": 2})

    assert result["dry_run"] is True
    assert result["delivery"]["status"] == "dry_run"
    assert len(result["brief"]["stories"]) == 2


def test_trigger_endpoint_accepts_scheduler_payload():
    client = TestClient(app)

    response = client.post(
        "/agent-scout/trigger",
        json={"dry_run": True, "top_n": 1, "live": False},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["dry_run"] is True
    assert len(payload["brief"]["stories"]) == 1


def test_pubsub_endpoint_decodes_scheduler_message():
    client = TestClient(app)
    message = base64.b64encode(
        json.dumps({"dry_run": True, "top_n": 1, "live": False}).encode("utf-8")
    ).decode("ascii")

    response = client.post("/agent-scout/pubsub", json={"message": {"data": message}})

    assert response.status_code == 200
    payload = response.json()
    assert payload["top_n"] == 1
    assert payload["delivery"]["status"] == "dry_run"


def test_trigger_endpoint_tolerates_empty_body():
    client = TestClient(app)

    response = client.post("/agent-scout/trigger")

    assert response.status_code == 200
    assert response.json()["delivery"]["status"] == "dry_run"


def test_scheduled_scout_reports_missing_delivery_config(monkeypatch):
    for name in [
        "AGENTSCOUT_DELIVERY",
        "AGENTSCOUT_WEBHOOK_URL",
        "AGENTSCOUT_EMAIL_TO",
        "AGENTSCOUT_EMAIL_FROM",
        "AGENTSCOUT_GMAIL_CLIENT_ID",
        "AGENTSCOUT_GMAIL_CLIENT_SECRET",
        "AGENTSCOUT_GMAIL_REFRESH_TOKEN",
    ]:
        monkeypatch.delenv(name, raising=False)

    result = run_scheduled_scout({"dry_run": False, "top_n": 1, "live": False})

    assert result["delivery"]["attempted"] is True
    assert result["delivery"]["status"] == "skipped_no_delivery"


def test_explicit_gmail_delivery_reports_missing_config(monkeypatch):
    monkeypatch.setenv("AGENTSCOUT_DELIVERY", "gmail")
    for name in [
        "AGENTSCOUT_EMAIL_TO",
        "AGENTSCOUT_EMAIL_FROM",
        "AGENTSCOUT_GMAIL_CLIENT_ID",
        "AGENTSCOUT_GMAIL_CLIENT_SECRET",
        "AGENTSCOUT_GMAIL_REFRESH_TOKEN",
    ]:
        monkeypatch.delenv(name, raising=False)

    result = run_scheduled_scout({"dry_run": False, "top_n": 1, "live": False})

    assert result["delivery"]["provider"] == "gmail"
    assert result["delivery"]["status"] == "skipped_missing_gmail_config"


SECRET_ENV = "AGENTSCOUT_TRIGGER_SECRET"
SEND = {"dry_run": False, "top_n": 1, "live": False}


def _pubsub_body(payload, secret=None):
    data = base64.b64encode(json.dumps(payload).encode("utf-8")).decode("ascii")
    message = {"data": data}
    if secret is not None:
        message["attributes"] = {"trigger_secret": secret}
    return {"message": message}


def test_real_send_is_refused_without_the_shared_secret():
    client = TestClient(app)
    cases = [  # (secret configured on the server, secret the caller supplies)
        (None, None),
        (None, "anything"),
        ("", ""),
        ("s3cret", None),
        ("s3cret", "wrong"),
    ]

    with patch("always_on_hn_briefing_agent.scheduler_api.send_brief") as send:
        for configured, supplied in cases:
            env = {} if configured is None else {SECRET_ENV: configured}
            headers = {} if supplied is None else {"X-Trigger-Secret": supplied}
            with patch.dict(os.environ, env, clear=True):
                trigger = client.post("/agent-scout/trigger", json=SEND, headers=headers)
                pubsub = client.post(
                    "/agent-scout/pubsub", json=_pubsub_body(SEND, supplied)
                )

            assert trigger.status_code == 401, (configured, supplied)
            assert pubsub.status_code == 401, (configured, supplied)

    send.assert_not_called()


def test_real_send_runs_with_the_shared_secret():
    client = TestClient(app)

    with patch.dict(os.environ, {SECRET_ENV: "s3cret"}, clear=True), patch(
        "always_on_hn_briefing_agent.scheduler_api.send_brief",
        return_value={"sent": True, "status": "sent"},
    ) as send:
        trigger = client.post(
            "/agent-scout/trigger", json=SEND, headers={"X-Trigger-Secret": "s3cret"}
        )
        pubsub = client.post("/agent-scout/pubsub", json=_pubsub_body(SEND, "s3cret"))

    assert trigger.status_code == 200
    assert trigger.json()["delivery"]["attempted"] is True
    assert pubsub.status_code == 200
    assert pubsub.json()["delivery"]["sent"] is True
    assert send.call_count == 2


def test_live_scan_is_refused_without_the_shared_secret():
    client = TestClient(app)

    with patch("always_on_hn_briefing_agent.scheduler_api.run_ambient_scout") as run:
        with patch.dict(os.environ, {}, clear=True):
            preview = client.get("/agent-scout/dry-run?live=true")
            trigger = client.post(
                "/agent-scout/trigger", json={"dry_run": True, "live": True}
            )
            pubsub = client.post(
                "/agent-scout/pubsub", json=_pubsub_body({"dry_run": True, "live": True})
            )
        with patch.dict(os.environ, {"AGENTSCOUT_LIVE_HN": "true"}, clear=True):
            live_by_default = client.post("/agent-scout/trigger")

    for response in (preview, trigger, pubsub, live_by_default):
        assert response.status_code == 401
    run.assert_not_called()


def test_live_dry_run_runs_with_the_shared_secret():
    client = TestClient(app)

    with patch.dict(os.environ, {SECRET_ENV: "s3cret"}, clear=True), patch(
        "always_on_hn_briefing_agent.scheduler_api.run_ambient_scout", return_value={}
    ) as run:
        response = client.get(
            "/agent-scout/dry-run?live=true", headers={"X-Trigger-Secret": "s3cret"}
        )

    assert response.status_code == 200
    assert run.call_args.kwargs["live"] is True


def test_pubsub_secret_that_is_not_valid_text_is_refused():
    client = TestClient(app)
    body = json.dumps(_pubsub_body(SEND, "\ud800"))  # a lone surrogate is legal in JSON

    with patch("always_on_hn_briefing_agent.scheduler_api.send_brief") as send:
        with patch.dict(os.environ, {SECRET_ENV: "s3cret"}, clear=True):
            response = client.post("/agent-scout/pubsub", content=body)

    assert response.status_code == 401
    send.assert_not_called()
