# SPDX-License-Identifier: Apache-2.0
import unittest
from typing import Any

from wireseal_agent import (
    build_effective_model,
    canonicalize_receipt_core,
    discover_mcp_tools,
    run_verified_completion,
    verify_receipt_ed25519,
)


class WiresealAgentTests(unittest.TestCase):
    def test_build_effective_model_deduplicates_modifiers(self) -> None:
        self.assertEqual(
            build_effective_model("wireseal/never-stop:redact", zdr=True, online=True),
            "wireseal/never-stop:redact:zdr:online",
        )
        self.assertEqual(
            build_effective_model("wireseal/never-stop:zdr:redact", zdr=True),
            "wireseal/never-stop:zdr:redact",
        )

    def test_canonicalize_receipt_core_sorts_keys_and_strips_signature(self) -> None:
        canonical = canonicalize_receipt_core(
            {
                "z": 1,
                "a": {"d": 2, "b": 3},
                "signature": "ignored",
                "merkleIndex": 7,
                "merkleRoot": "root",
            }
        )
        self.assertEqual(canonical, '{"a":{"b":3,"d":2},"z":1}')

    def test_discover_mcp_tools_parses_jsonrpc_response(self) -> None:
        def fake_http(url: str, **kwargs: Any) -> tuple[int, dict[str, str], dict[str, Any]]:
            self.assertEqual(url, "https://api.wireseal.dev/mcp")
            self.assertEqual(kwargs["payload"]["method"], "tools/list")
            return (
                200,
                {},
                {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "result": {
                        "tools": [
                            {"name": "wireseal_list_live_models", "description": "List live models"},
                            {"name": "wireseal_verify_receipt", "description": "Verify Ed25519 receipt"},
                        ]
                    },
                },
            )

        tools = discover_mcp_tools(http_fn=fake_http)
        self.assertEqual(len(tools), 2)
        self.assertEqual(tools[0]["name"], "wireseal_list_live_models")

    def test_run_verified_completion_extracts_headers_and_verifies(self) -> None:
        calls: list[str] = []

        def fake_http(url: str, **kwargs: Any) -> tuple[int, dict[str, str], dict[str, Any]]:
            calls.append(url)
            if url.endswith("/chat/completions"):
                self.assertEqual(kwargs["headers"]["X-Wireseal-Zdr-Only"], "true")
                self.assertEqual(kwargs["payload"]["model"], "wireseal/never-stop:redact:zdr")
                return (
                    200,
                    {
                        "x-wireseal-receipt-id": "rcpt_mock_1234567890abcdef",
                        "x-wireseal-model-served": "deepseek/deepseek-v4.1-flash-1214",
                        "x-wireseal-upstream-provider": "groq",
                        "x-wireseal-zdr-enforced": "true",
                        "x-wireseal-redacted-count": "1",
                    },
                    {"choices": [{"message": {"content": "Verified answer."}}]},
                )
            if "/v1/receipts/" in url:
                return 200, {}, {"keyId": "wireseal-test-v1", "signature": "bad", "receiptId": "rcpt_mock_1234567890abcdef"}
            if url.endswith("/v1/jwks"):
                return 200, {}, {"keys": []}
            raise AssertionError(f"Unexpected URL: {url}")

        res = run_verified_completion(
            "Hello",
            api_key="wsl_live_test",
            model="wireseal/never-stop:redact",
            zdr=True,
            verify=True,
            http_fn=fake_http,
        )
        self.assertEqual(res.content, "Verified answer.")
        self.assertEqual(res.upstream_provider, "groq")
        self.assertEqual(res.redacted_count, 1)
        self.assertTrue(res.zdr_enforced)
        self.assertEqual(res.signature_verified, False)
        self.assertEqual(len(calls), 3)

    def test_verify_receipt_rejects_missing_signature(self) -> None:
        valid, reason = verify_receipt_ed25519({}, {"keys": []})
        self.assertFalse(valid)
        self.assertEqual(reason, "missing_signature_or_key_id")


if __name__ == "__main__":
    unittest.main()
