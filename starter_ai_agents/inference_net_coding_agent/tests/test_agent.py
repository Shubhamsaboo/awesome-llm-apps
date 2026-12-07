"""Deterministic offline unit tests for the Inference.net coding agent."""

from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from agent import (
    AgentConfig,
    DEFAULT_ANTHROPIC_BASE_URL,
    DEFAULT_MODEL,
    DEFAULT_OPENAI_BASE_URL,
    build_endpoint_and_payload,
    load_code_context,
    parse_response,
    review_code,
)


class TestInferenceNetCodingAgent(unittest.TestCase):
    def test_from_env_requires_api_key(self) -> None:
        with self.assertRaises(ValueError):
            AgentConfig.from_env({})

    def test_from_env_defaults_to_openai_mode(self) -> None:
        cfg = AgentConfig.from_env({"INFERENCE_API_KEY": "test-key"})
        self.assertEqual(cfg.api_mode, "openai")
        self.assertEqual(cfg.base_url, DEFAULT_OPENAI_BASE_URL)
        self.assertEqual(cfg.model, DEFAULT_MODEL)

    def test_from_env_anthropic_mode(self) -> None:
        cfg = AgentConfig.from_env(
            {
                "INFERENCE_API_KEY": "test-key",
                "INFERENCE_API_MODE": "anthropic",
                "INFERENCE_MODEL": "kimi-k3.1-pro-cyber",
            }
        )
        self.assertEqual(cfg.api_mode, "anthropic")
        self.assertEqual(cfg.base_url, DEFAULT_ANTHROPIC_BASE_URL)
        self.assertEqual(cfg.model, "kimi-k3.1-pro-cyber")

    def test_build_openai_payload(self) -> None:
        cfg = AgentConfig(api_key="test-key", model="deepseek-v4.1-flash")
        url, headers, payload = build_endpoint_and_payload(cfg, "Review this file")
        self.assertEqual(url, "https://api.inference.net/v1/chat/completions")
        self.assertEqual(headers["Authorization"], "Bearer test-key")
        self.assertEqual(payload["model"], "deepseek-v4.1-flash")
        self.assertEqual(payload["messages"][0]["role"], "system")
        self.assertEqual(payload["messages"][1]["content"], "Review this file")

    def test_build_anthropic_payload_strips_v1_suffix(self) -> None:
        cfg = AgentConfig(
            api_key="test-key",
            model="moonshotai/kimi-k3.1-pro",
            base_url="https://api.inference.net/v1",
            api_mode="anthropic",
        )
        url, headers, payload = build_endpoint_and_payload(cfg, "Audit auth.py")
        self.assertEqual(url, "https://api.inference.net/v1/messages")
        self.assertEqual(headers["Authorization"], "Bearer test-key")
        self.assertEqual(headers["anthropic-version"], "2023-06-01")
        self.assertIn("system", payload)
        self.assertEqual(payload["messages"][0]["role"], "user")

    def test_parse_openai_response_with_cached_tokens(self) -> None:
        raw = {
            "model": "moonshotai/kimi-k3.1-pro",
            "choices": [{"message": {"content": "No critical defects found."}}],
            "usage": {
                "prompt_tokens": 1200,
                "completion_tokens": 85,
                "prompt_tokens_details": {"cached_tokens": 1000},
            },
        }
        result = parse_response("openai", raw, fallback_model=DEFAULT_MODEL)
        self.assertEqual(result.content, "No critical defects found.")
        self.assertEqual(result.input_tokens, 1200)
        self.assertEqual(result.cached_input_tokens, 1000)
        self.assertEqual(result.output_tokens, 85)

    def test_parse_anthropic_response_with_cached_tokens(self) -> None:
        raw = {
            "model": "kimi-k3.1-pro-cyber",
            "content": [{"type": "text", "text": "High: unsanitized SQL parameter."}],
            "usage": {
                "input_tokens": 900,
                "cache_read_input_tokens": 750,
                "output_tokens": 60,
            },
        }
        result = parse_response("anthropic", raw, fallback_model=DEFAULT_MODEL)
        self.assertEqual(result.content, "High: unsanitized SQL parameter.")
        self.assertEqual(result.cached_input_tokens, 750)

    def test_load_code_context_enforces_size_limit(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            small = Path(tmpdir) / "ok.py"
            small.write_text("print('ok')\n", encoding="utf-8")
            ctx = load_code_context([small], max_file_bytes=64)
            self.assertIn("print('ok')", ctx)

            large = Path(tmpdir) / "big.py"
            large.write_text("x" * 100, encoding="utf-8")
            with self.assertRaises(ValueError):
                load_code_context([large], max_file_bytes=64)

    def test_review_code_uses_injected_transport(self) -> None:
        captured: dict[str, object] = {}

        def fake_transport(url, headers, payload, timeout):
            captured["url"] = url
            captured["timeout"] = timeout
            return {
                "model": payload["model"],
                "choices": [{"message": {"content": "Looks clean."}}],
                "usage": {
                    "prompt_tokens": 200,
                    "completion_tokens": 12,
                    "prompt_tokens_details": {"cached_tokens": 150},
                },
            }

        cfg = AgentConfig(api_key="test-key", model="glm-5.3")
        result = review_code(cfg, "def f(): return 1", "Check edge cases", fake_transport)
        self.assertEqual(captured["url"], "https://api.inference.net/v1/chat/completions")
        self.assertEqual(result.content, "Looks clean.")
        self.assertEqual(result.cached_input_tokens, 150)


if __name__ == "__main__":
    unittest.main()
