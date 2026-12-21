#!/usr/bin/env python3
"""Deterministic offline unit tests for bebee-jobs-salaries skill."""

import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL_SCRIPTS = os.path.abspath(
    os.path.join(HERE, "..", "..", "bebee-jobs-salaries", "scripts")
)
sys.path.insert(0, SKILL_SCRIPTS)
import bebee_mcp  # noqa: E402


class TestBebeeMcpClient(unittest.TestCase):
    def test_pinned_endpoint(self):
        self.assertEqual(bebee_mcp.MCP_URL, "https://bebee.com/mcp")

    def test_validate_country_accepts_alpha2(self):
        self.assertEqual(bebee_mcp.validate_country("ES"), "es")
        self.assertEqual(bebee_mcp.validate_country(" pt "), "pt")

    def test_validate_country_rejects_invalid(self):
        for bad in ("", "usa", "12", "e", "e$"):
            with self.assertRaises(ValueError):
                bebee_mcp.validate_country(bad)

    def test_build_salary_payload(self):
        args = bebee_mcp.parse_args(
            ["salary", "--country", "ES", "--occupation", "Software Engineer", "--city", "Madrid"]
        )
        payload = bebee_mcp.build_rpc_payload(args.command, args)
        self.assertEqual(payload["method"], "tools/call")
        self.assertEqual(payload["params"]["name"], "get_salary_benchmark")
        self.assertEqual(
            payload["params"]["arguments"],
            {"country": "es", "occupation": "Software Engineer", "city": "Madrid"},
        )

    def test_offline_fixture_salary_success(self):
        sample = {
            "jsonrpc": "2.0",
            "id": 1,
            "result": {
                "isError": False,
                "structuredContent": {
                    "country": "es",
                    "currency": "EUR",
                    "p50": 61000,
                    "benchmarkDisclosure": "modeled_benchmark",
                },
                "content": [{"type": "text", "text": "Median annual pay: EUR 61,000"}],
            },
        }
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as tf:
            json.dump(sample, tf)
            fixture = tf.name
        try:
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = bebee_mcp.main(
                    ["--fixture", fixture, "salary", "--country", "es", "--occupation", "Software Engineer"]
                )
            self.assertEqual(rc, 0)
            out = json.loads(buf.getvalue())
            self.assertTrue(out["ok"])
            self.assertEqual(out["data"]["p50"], 61000)
            self.assertEqual(out["data"]["currency"], "EUR")
        finally:
            os.unlink(fixture)

    def test_offline_fixture_rpc_error_returns_nonzero(self):
        sample = {
            "jsonrpc": "2.0",
            "id": 1,
            "error": {"code": -32602, "message": "Unknown tool name."},
        }
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as tf:
            json.dump(sample, tf)
            fixture = tf.name
        try:
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = bebee_mcp.main(["--fixture", fixture, "list-tools"])
            self.assertEqual(rc, 1)
            out = json.loads(buf.getvalue())
            self.assertFalse(out["ok"])
            self.assertIn("Unknown tool", out["error"])
        finally:
            os.unlink(fixture)

    def test_offline_fixture_list_tools(self):
        sample = {
            "jsonrpc": "2.0",
            "id": 1,
            "result": {
                "tools": [
                    {"name": "get_salary_benchmark", "description": "Salary percentiles."},
                    {"name": "get_skill_salary_premium", "description": "Skill premium."},
                ]
            },
        }
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as tf:
            json.dump(sample, tf)
            fixture = tf.name
        try:
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = bebee_mcp.main(["--fixture", fixture, "list-tools"])
            self.assertEqual(rc, 0)
            out = json.loads(buf.getvalue())
            self.assertEqual(len(out["tools"]), 2)
        finally:
            os.unlink(fixture)

    def test_timeout_bounds(self):
        with self.assertRaises(ValueError):
            bebee_mcp.validate_timeout(0)
        with self.assertRaises(ValueError):
            bebee_mcp.validate_timeout(999)

    def test_cli_rejects_bad_country_with_exit_2(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = bebee_mcp.main(["salary", "--country", "INVALID", "--occupation", "Engineer"])
        self.assertEqual(rc, 2)
        out = json.loads(buf.getvalue())
        self.assertFalse(out["ok"])


if __name__ == "__main__":
    unittest.main()
