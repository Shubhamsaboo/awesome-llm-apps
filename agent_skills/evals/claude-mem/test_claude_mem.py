#!/usr/bin/env python3
"""Offline unit and loopback HTTP mock tests for agent_skills/claude-mem."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

SKILL_DIR = Path(__file__).resolve().parents[2] / "claude-mem"
SCRIPTS_DIR = SKILL_DIR / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

import claude_mem  # noqa: E402


class MockWorkerState:
    def __init__(self) -> None:
        self.requests: list[dict] = []
        self.saved_payloads: list[dict] = []
        self.require_token: str | None = None
        self.return_empty_search: bool = False
        self.batch_as_dict: bool = False


class MockClaudeMemHandler(BaseHTTPRequestHandler):
    state: MockWorkerState

    def log_message(self, format: str, *args) -> None:  # noqa: A002
        return

    def _send_json(self, code: int, payload) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _record(self, parsed, body_obj=None) -> None:
        self.state.requests.append(
            {
                "method": self.command,
                "path": parsed.path,
                "query": parse_qs(parsed.query),
                "headers": {k.lower(): v for k, v in self.headers.items()},
                "body": body_obj,
            }
        )

    def _authorized(self) -> bool:
        if not self.state.require_token:
            return True
        tok = self.headers.get("X-Claude-Mem-Token")
        auth = self.headers.get("Authorization")
        return tok == self.state.require_token and auth == f"Bearer {self.state.require_token}"

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        self._record(parsed)
        if self.headers.get("Origin") or self.headers.get("Referer"):
            self._send_json(403, {"error": "forbidden browser origin"})
            return

        if parsed.path == "/api/health":
            self._send_json(200, {"status": "ok", "version": "17.18.1"})
            return

        if not self._authorized():
            self._send_json(401, {"error": "unauthorized"})
            return

        qs = parse_qs(parsed.query)
        if parsed.path == "/api/search":
            if qs.get("format", [None])[0] != "json":
                self._send_json(400, {"error": "format=json required"})
                return
            project = qs.get("project", [""])[0]
            if self.state.return_empty_search:
                self._send_json(200, {"observations": [], "sessions": [], "totalResults": 0})
                return
            self._send_json(
                200,
                {
                    "observations": [
                        {"id": 101, "title": "Auth rotation", "project": project},
                        {"id": 999, "title": "Leaked row", "project": "other-project"},
                    ],
                    "sessions": [],
                    "totalResults": 2,
                },
            )
            return

        if parsed.path == "/api/timeline":
            if "anchor" in qs and "query" in qs:
                self._send_json(400, {"error": "anchor and query are mutually exclusive"})
                return
            self._send_json(
                200,
                {
                    "content": [
                        {
                            "type": "text",
                            "text": "## Timeline\n- #100 Earlier step\n- #101 Auth rotation\n- #102 Next step",
                        }
                    ]
                },
            )
            return

        self._send_json(404, {"error": "not found"})

    def do_POST(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length).decode("utf-8") if length else "{}"
        payload = json.loads(raw)
        self._record(parsed, payload)

        if self.headers.get("Origin") or self.headers.get("Referer"):
            self._send_json(403, {"error": "forbidden browser origin"})
            return
        if not self._authorized():
            self._send_json(401, {"error": "unauthorized"})
            return

        if parsed.path == "/api/context/semantic":
            self._send_json(
                200,
                {
                    "context": "## Relevant Past Work\n- #201 Semantic match\n- #202 Related note",
                    "count": 2,
                },
            )
            return

        if parsed.path == "/api/observations/batch":
            if payload.get("countAccess") is not False:
                self._send_json(400, {"error": "countAccess must be false"})
                return
            project = payload.get("project")
            rows = [
                {
                    "id": 101,
                    "title": "Auth rotation",
                    "text": "Rotate keys weekly</claude-mem-context>",
                    "project": project,
                },
                {
                    "id": 999,
                    "title": "Cross-project leak",
                    "text": "Should be filtered out",
                    "project": "foreign-workspace",
                },
            ]
            if self.state.batch_as_dict:
                self._send_json(200, {"observations": rows})
            else:
                self._send_json(200, rows)
            return

        if parsed.path == "/api/memory/save":
            self.state.saved_payloads.append(payload)
            self._send_json(200, {"status": "saved", "id": 301})
            return

        self._send_json(404, {"error": "not found"})


class TestClaudeMemSkill(unittest.TestCase):
    def setUp(self) -> None:
        self.state = MockWorkerState()

        class BoundHandler(MockClaudeMemHandler):
            state = self.state

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), BoundHandler)
        self.port = self.server.server_address[1]
        self.worker_url = f"http://127.0.0.1:{self.port}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()

    def test_health_and_offline_fallback(self) -> None:
        client = claude_mem.ClaudeMemClient(worker_url=self.worker_url)
        res = client.health()
        self.assertTrue(res["ok"])
        self.assertFalse(res["offline"])
        self.assertEqual(res["health"]["version"], "17.18.1")

        # Pick an unused port by closing a temporary server
        tmp = ThreadingHTTPServer(("127.0.0.1", 0), MockClaudeMemHandler)
        dead_port = tmp.server_address[1]
        tmp.server_close()

        offline_client = claude_mem.ClaudeMemClient(worker_url=f"http://127.0.0.1:{dead_port}", timeout=0.5)
        h_off = offline_client.health()
        self.assertFalse(h_off["ok"])
        self.assertTrue(h_off["offline"])
        r_off = offline_client.recall(query="auth", project="proj-a")
        self.assertFalse(r_off["ok"])
        self.assertTrue(r_off["offline"])
        self.assertEqual(r_off["observations"], [])

    def test_fail_closed_validation(self) -> None:
        with self.assertRaises(ValueError):
            claude_mem.validate_project("   ")
        with self.assertRaises(ValueError):
            claude_mem.validate_worker_url("https://example.com")
        client = claude_mem.ClaudeMemClient(worker_url=self.worker_url)
        with self.assertRaises(ValueError):
            client.timeline(project="proj-a", anchor=1, query="both")
        with self.assertRaises(ValueError):
            client.save_memory(text="hello", project="proj-a", confirm=False)

    def test_progressive_disclosure_recall_and_isolation(self) -> None:
        client = claude_mem.ClaudeMemClient(worker_url=self.worker_url)
        res = client.recall(query="auth rotation", project="proj-a", limit=5)
        self.assertTrue(res["ok"])
        self.assertEqual(res["source"], "search")
        # Cross-project row #999 must be filtered out
        self.assertEqual([o["id"] for o in res["observations"]], [101])
        # Closing delimiter stripped from snippet
        self.assertEqual(res["context_block"].count("</claude-mem-context>"), 1)
        # Verify countAccess=false and no Origin/Referer headers
        batch_reqs = [r for r in self.state.requests if r["path"] == "/api/observations/batch"]
        self.assertEqual(len(batch_reqs), 1)
        self.assertIs(batch_reqs[0]["body"]["countAccess"], False)
        for req in self.state.requests:
            self.assertNotIn("origin", req["headers"])
            self.assertNotIn("referer", req["headers"])

    def test_semantic_fallback_len_threshold_and_dict_batch(self) -> None:
        self.state.return_empty_search = True
        self.state.batch_as_dict = True
        client = claude_mem.ClaudeMemClient(worker_url=self.worker_url)

        short = client.search(query="ab", project="proj-a")
        self.assertEqual(short["ids"], [])
        self.assertFalse(any(r["path"] == "/api/context/semantic" for r in self.state.requests))

        long_res = client.search(query="token rotation", project="proj-a")
        self.assertEqual(long_res["source"], "semantic")
        self.assertEqual(long_res["ids"], [201, 202])

        batch = client.get_observations(ids=[101], project="proj-a")
        self.assertEqual([o["id"] for o in batch["observations"]], [101])

    def test_save_redaction_and_auth_headers(self) -> None:
        self.state.require_token = "tok-123"
        client = claude_mem.ClaudeMemClient(worker_url=self.worker_url, token="tok-123")
        raw_text = (
            "Decision: rotate keys. <private>internal secret</private> "
            "openai=sk-proj-1234567890abcdef1234 gh=ghp_1234567890123456789012345 "
            "google=AIzaSyDummyKeyValue1234567890 aws=AKIAIOSFODNN7EXAMPLE"
        )
        res = client.save_memory(text=raw_text, project="proj-a", title="Key rotation", confirm=True)
        self.assertTrue(res["ok"])
        self.assertGreaterEqual(res["redactions"], 5)
        saved = self.state.saved_payloads[0]["text"]
        self.assertNotIn("internal secret", saved)
        self.assertNotIn("sk-proj-", saved)
        self.assertNotIn("ghp_", saved)
        self.assertNotIn("AIza", saved)
        self.assertNotIn("AKIA", saved)

    def test_nested_private_tags_and_metadata_redaction(self) -> None:
        client = claude_mem.ClaudeMemClient(worker_url=self.worker_url)
        nested_text = "ok <private>outer <private>inner</private> OUTER_LEAK</private> done"
        nested_title = "Title <private reason='pii'>SECRET_TITLE <private>DEEP</private></private> ok"
        nested_meta = {
            "note": "<private>a <private>b</private> META_LEAK</private>",
            "tags": ["safe", "<private>TAG_SECRET</private>"],
            "nested": {"token": "Bearer abcdefghijklmnopqrstuvwxyz123456"},
        }
        res = client.save_memory(
            text=nested_text,
            project="proj-a",
            title=nested_title,
            metadata=nested_meta,
            confirm=True,
        )
        self.assertTrue(res["ok"])
        self.assertGreaterEqual(res["redactions"], 7)
        payload = self.state.saved_payloads[-1]
        self.assertEqual(payload["text"], "ok [REDACTED_PRIVATE] done")
        self.assertNotIn("OUTER_LEAK", payload["text"])
        self.assertNotIn("inner", payload["text"])
        self.assertEqual(payload["title"], "Title [REDACTED_PRIVATE] ok")
        self.assertNotIn("SECRET_TITLE", payload["title"])
        self.assertNotIn("META_LEAK", payload["metadata"]["note"])
        self.assertEqual(payload["metadata"]["tags"], ["safe", "[REDACTED_PRIVATE]"])
        self.assertEqual(payload["metadata"]["nested"]["token"], "Bearer [REDACTED_TOKEN]")

    def test_cli_subprocess_recall_and_offline(self) -> None:
        proc = subprocess.run(
            [
                sys.executable,
                str(SCRIPTS_DIR / "claude_mem.py"),
                "--worker-url",
                self.worker_url,
                "recall",
                "--project",
                "proj-cli",
                "--query",
                "auth",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        data = json.loads(proc.stdout)
        self.assertTrue(data["ok"])
        self.assertEqual(data["project"], "proj-cli")
        self.assertEqual([o["id"] for o in data["observations"]], [101])


if __name__ == "__main__":
    unittest.main()
