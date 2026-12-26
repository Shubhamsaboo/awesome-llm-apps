"""Deterministic offline tests for the SparkRay Multimodal Studio Agent."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import pytest
from sparkray import SparkRayBudgetExceededError, SparkRayClient

from agent import build_asset_specs, run_guarded_pipeline


class _MockSparkRayServer:
    def __init__(self) -> None:
        self.requests: list[dict[str, Any]] = []
        self.poll_counts: dict[str, int] = {}
        self.quote_prices: dict[str, tuple[str, str]] = {
            "flux/schnell": ("0.0300", "0.0300"),
            "elevenlabs/tts-v3": ("0.0200", "0.0250"),
        }

        parent = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                return

            def _read_json(self) -> dict[str, Any]:
                length = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(length) if length > 0 else b"{}"
                return json.loads(raw.decode("utf-8"))

            def _send_json(self, status: int, body: dict[str, Any]) -> None:
                payload = json.dumps(body).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def do_POST(self) -> None:  # noqa: N802
                body = self._read_json()
                parent.requests.append(
                    {
                        "method": "POST",
                        "path": self.path,
                        "auth": self.headers.get("Authorization"),
                        "idempotency_key": self.headers.get("Idempotency-Key"),
                        "body": body,
                    }
                )
                if self.path == "/api/v1/jobs/quote":
                    model = body["model"]
                    amount, worst = parent.quote_prices.get(model, ("0.0500", "0.0500"))
                    self._send_json(
                        200,
                        {
                            "code": 200,
                            "data": {
                                "model": model,
                                "amountUsd": amount,
                                "maxAmountUsd": worst,
                                "currency": "USD",
                            },
                        },
                    )
                    return

                if self.path == "/v1/tasks":
                    idx = sum(1 for r in parent.requests if r["path"] == "/v1/tasks")
                    task_id = f"tsk_mock_{idx}"
                    self._send_json(
                        202,
                        {
                            "taskId": task_id,
                            "model": body["model"],
                            "state": "queued",
                            "estimatedCost": body.get("expectedCost", "0.0300"),
                        },
                    )
                    return

                self._send_json(404, {"error": {"message": "not found"}})

            def do_GET(self) -> None:  # noqa: N802
                parent.requests.append({"method": "GET", "path": self.path})
                if self.path.startswith("/v1/tasks/"):
                    task_id = self.path.removeprefix("/v1/tasks/")
                    count = parent.poll_counts.get(task_id, 0) + 1
                    parent.poll_counts[task_id] = count
                    if count == 1:
                        self._send_json(
                            200,
                            {
                                "taskId": task_id,
                                "model": "flux/schnell",
                                "state": "running",
                                "errorCode": "review_pending",
                            },
                        )
                        return
                    self._send_json(
                        200,
                        {
                            "taskId": task_id,
                            "model": "flux/schnell",
                            "state": "succeeded",
                            "cost": "0.0300",
                            "settled": True,
                            "output": {"assets": [{"url": f"https://cdn.example/{task_id}.bin"}]},
                        },
                    )
                    return
                self._send_json(404, {"error": {"message": "not found"}})

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    @property
    def base_url(self) -> str:
        host, port = self._server.server_address
        return f"http://{host}:{port}"

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._server.shutdown()
        self._server.server_close()


@pytest.fixture()
def mock_server():
    srv = _MockSparkRayServer()
    srv.start()
    try:
        yield srv
    finally:
        srv.stop()


def test_build_asset_specs_respects_env_overrides() -> None:
    specs = build_asset_specs(
        "Solar espresso machine launch",
        include_audio=True,
        env={
            "SPARKRAY_IMAGE_MODEL": "custom/image-v2",
            "SPARKRAY_AUDIO_MODEL": "custom/audio-v2",
        },
    )
    assert [s.model for s in specs] == ["custom/image-v2", "custom/audio-v2"]


def test_dry_run_quotes_without_creating_paid_tasks(mock_server: _MockSparkRayServer) -> None:
    with SparkRayClient(api_key="sk-sr-test", base_url=mock_server.base_url) as client:
        report = run_guarded_pipeline(
            client,
            "Minimalist desk lamp campaign",
            include_audio=True,
            max_cost_usd="0.10",
            execute=False,
        )

    assert report["mode"] == "dry_run"
    assert report["plan"]["total_amount_usd"] == "0.0500"
    assert report["plan"]["total_worst_case_usd"] == "0.0550"
    assert report["results"] == []
    assert [r["path"] for r in mock_server.requests] == [
        "/api/v1/jobs/quote",
        "/api/v1/jobs/quote",
    ]


def test_budget_guard_blocks_before_any_paid_task(mock_server: _MockSparkRayServer) -> None:
    with SparkRayClient(api_key="sk-sr-test", base_url=mock_server.base_url) as client:
        with pytest.raises(SparkRayBudgetExceededError):
            run_guarded_pipeline(
                client,
                "Over-budget launch asset",
                include_audio=True,
                max_cost_usd="0.05",
                execute=True,
            )

    assert all(r["path"] == "/api/v1/jobs/quote" for r in mock_server.requests)


def test_execute_sends_expected_cost_idempotency_and_polls_review_pending(
    mock_server: _MockSparkRayServer,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("sparkray._client.time.sleep", lambda _secs: None)
    with SparkRayClient(api_key="sk-sr-test", base_url=mock_server.base_url) as client:
        report = run_guarded_pipeline(
            client,
            "Compact synth product launch",
            include_audio=True,
            max_cost_usd="0.10",
            execute=True,
            timeout_seconds=10.0,
        )

    assert report["mode"] == "executed"
    assert len(report["results"]) == 2
    assert report["results"][0]["state"] == "succeeded"
    assert report["results"][0]["urls"] == ["https://cdn.example/tsk_mock_1.bin"]

    create_calls = [r for r in mock_server.requests if r["path"] == "/v1/tasks"]
    assert len(create_calls) == 2
    assert create_calls[0]["body"]["expectedCost"] == "0.0300"
    assert create_calls[1]["body"]["expectedCost"] == "0.0200"
    assert create_calls[0]["idempotency_key"]
    assert create_calls[0]["idempotency_key"] != create_calls[1]["idempotency_key"]
