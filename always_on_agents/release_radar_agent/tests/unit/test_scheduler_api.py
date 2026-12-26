import base64
import json
import os
from unittest.mock import patch

from fastapi.testclient import TestClient

from always_on_agents.release_radar_agent.delivery import send_brief
from always_on_agents.release_radar_agent.scheduler_api import (
    app,
    run_scheduled_radar,
)


def test_scheduled_radar_defaults_to_sample_dry_run():
    result = run_scheduled_radar({"top_n": 2, "live": False})

    assert result["dry_run"] is True
    assert result["delivery"]["status"] == "dry_run"
    assert result["brief"]["watch_mode"] == "sample"
    assert len(result["brief"]["releases"]) == 2


def test_delivery_without_credentials_never_calls_network():
    payload = run_scheduled_radar({"dry_run": True, "top_n": 1, "live": False})[
        "brief"
    ]

    with patch.dict(os.environ, {}, clear=True), patch(
        "urllib.request.urlopen"
    ) as urlopen:
        delivery = send_brief(payload)

    assert delivery["sent"] is False
    assert delivery["status"] == "skipped_no_delivery"
    urlopen.assert_not_called()


def test_explicit_non_dry_run_still_requires_delivery_configuration():
    with patch.dict(os.environ, {}, clear=True), patch(
        "urllib.request.urlopen"
    ) as urlopen:
        result = run_scheduled_radar({"dry_run": False, "top_n": 1, "live": False})

    assert result["delivery"]["attempted"] is True
    assert result["delivery"]["sent"] is False
    assert result["delivery"]["status"] == "skipped_no_delivery"
    urlopen.assert_not_called()


def test_scheduler_manifest_path_is_server_configured(tmp_path):
    requested_manifest = tmp_path / "package.json"
    requested_manifest.write_text('{"dependencies": {"react": "18.2.0"}}')

    with patch.dict(os.environ, {}, clear=True):
        result = run_scheduled_radar(
            {
                "dry_run": True,
                "live": False,
                "manifest_path": str(requested_manifest),
            }
        )

    assert result["brief"]["manifest_path"] == "deterministic sample data"


def test_trigger_and_pubsub_endpoints_return_briefs():
    client = TestClient(app)
    response = client.post(
        "/release-radar/trigger",
        json={"dry_run": True, "top_n": 1, "live": False},
    )
    message = base64.b64encode(
        json.dumps({"dry_run": True, "top_n": 1, "live": False}).encode("utf-8")
    ).decode("ascii")
    pubsub_response = client.post(
        "/release-radar/pubsub", json={"message": {"data": message}}
    )

    assert response.status_code == 200
    assert response.json()["brief"]["releases"]
    assert pubsub_response.status_code == 200
    assert pubsub_response.json()["delivery"]["status"] == "dry_run"


SECRET_ENV = "RELEASE_RADAR_TRIGGER_SECRET"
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

    with patch("always_on_agents.release_radar_agent.scheduler_api.send_brief") as send:
        for configured, supplied in cases:
            env = {} if configured is None else {SECRET_ENV: configured}
            headers = {} if supplied is None else {"X-Trigger-Secret": supplied}
            with patch.dict(os.environ, env, clear=True):
                trigger = client.post("/release-radar/trigger", json=SEND, headers=headers)
                pubsub = client.post(
                    "/release-radar/pubsub", json=_pubsub_body(SEND, supplied)
                )

            assert trigger.status_code == 401, (configured, supplied)
            assert pubsub.status_code == 401, (configured, supplied)

    send.assert_not_called()


def test_real_send_runs_with_the_shared_secret():
    client = TestClient(app)

    with patch.dict(os.environ, {SECRET_ENV: "s3cret"}, clear=True), patch(
        "always_on_agents.release_radar_agent.scheduler_api.send_brief",
        return_value={"sent": True, "status": "sent"},
    ) as send:
        trigger = client.post(
            "/release-radar/trigger", json=SEND, headers={"X-Trigger-Secret": "s3cret"}
        )
        pubsub = client.post("/release-radar/pubsub", json=_pubsub_body(SEND, "s3cret"))

    assert trigger.status_code == 200
    assert trigger.json()["delivery"]["attempted"] is True
    assert pubsub.status_code == 200
    assert pubsub.json()["delivery"]["sent"] is True
    assert send.call_count == 2


def test_live_scan_is_refused_without_the_shared_secret():
    client = TestClient(app)

    with patch("always_on_agents.release_radar_agent.scheduler_api.run_release_radar") as run:
        with patch.dict(os.environ, {}, clear=True):
            preview = client.get("/release-radar/dry-run?live=true")
            trigger = client.post(
                "/release-radar/trigger", json={"dry_run": True, "live": True}
            )
            pubsub = client.post(
                "/release-radar/pubsub", json=_pubsub_body({"dry_run": True, "live": True})
            )
        with patch.dict(os.environ, {"RELEASE_RADAR_LIVE_GITHUB": "true"}, clear=True):
            live_by_default = client.post("/release-radar/trigger")

    for response in (preview, trigger, pubsub, live_by_default):
        assert response.status_code == 401
    run.assert_not_called()


def test_live_dry_run_runs_with_the_shared_secret():
    client = TestClient(app)

    with patch.dict(os.environ, {SECRET_ENV: "s3cret"}, clear=True), patch(
        "always_on_agents.release_radar_agent.scheduler_api.run_release_radar", return_value={}
    ) as run:
        response = client.get(
            "/release-radar/dry-run?live=true", headers={"X-Trigger-Secret": "s3cret"}
        )

    assert response.status_code == 200
    assert run.call_args.kwargs["live"] is True


def test_pubsub_secret_that_is_not_valid_text_is_refused():
    client = TestClient(app)
    body = json.dumps(_pubsub_body(SEND, "\ud800"))  # a lone surrogate is legal in JSON

    with patch("always_on_agents.release_radar_agent.scheduler_api.send_brief") as send:
        with patch.dict(os.environ, {SECRET_ENV: "s3cret"}, clear=True):
            response = client.post("/release-radar/pubsub", content=body)

    assert response.status_code == 401
    send.assert_not_called()
