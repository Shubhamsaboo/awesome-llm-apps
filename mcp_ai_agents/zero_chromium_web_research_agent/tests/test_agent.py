"""Deterministic offline unit tests for the Zero-Chromium Web Research MCP Agent."""

from __future__ import annotations

import asyncio
import json
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import Any

APP_DIR = Path(__file__).resolve().parents[1]
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from agent import filter_allowed_tools, run_research
from citations import CitationLedger
from config import AgentConfig, DEFAULT_READ_ONLY_TOOLS
from mcp_stdio import McpToolResult, McpToolSpec, normalize_mcp_call_result, truncate_text


class FakeMcpBackend:
    def __init__(
        self,
        tools: list[McpToolSpec],
        responses: dict[str, McpToolResult | Exception],
    ) -> None:
        self._tools = tools
        self._responses = responses
        self.calls: list[tuple[str, dict[str, Any]]] = []

    async def list_tools(self) -> list[McpToolSpec]:
        return list(self._tools)

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> McpToolResult:
        self.calls.append((name, arguments))
        outcome = self._responses[name]
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


class FakeLlmClient:
    def __init__(self, turns: list[Any]) -> None:
        self._turns = list(turns)
        self.requests: list[dict[str, Any]] = []

    async def create_completion(
        self,
        *,
        model: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
    ) -> Any:
        self.requests.append({"model": model, "messages": list(messages), "tools": tools})
        if not self._turns:
            raise AssertionError("Unexpected extra LLM call")
        return self._turns.pop(0)


def _tool_call(call_id: str, name: str, arguments: str) -> Any:
    return SimpleNamespace(
        id=call_id,
        type="function",
        function=SimpleNamespace(name=name, arguments=arguments),
    )


def _completion(*, content: str | None = None, tool_calls: list[Any] | None = None) -> Any:
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content, tool_calls=tool_calls))]
    )


def _sample_tools() -> list[McpToolSpec]:
    return [
        McpToolSpec(
            name="diting_search",
            description="21-engine meta-search",
            input_schema={
                "type": "object",
                "properties": {"q": {"type": "string"}},
                "required": ["q"],
            },
        ),
        McpToolSpec(
            name="diting_fetch",
            description="Fetch page as citations Markdown",
            input_schema={
                "type": "object",
                "properties": {"url": {"type": "string"}, "format": {"type": "string"}},
                "required": ["url"],
            },
        ),
        McpToolSpec(
            name="diting_download",
            description="Download binary file to disk",
            input_schema={
                "type": "object",
                "properties": {"url": {"type": "string"}},
                "required": ["url"],
            },
        ),
    ]


class ConfigTests(unittest.TestCase):
    def test_from_env_defaults_and_bounds(self) -> None:
        cfg = AgentConfig.from_env({})
        self.assertEqual(cfg.model, "gpt-4.1-mini")
        self.assertEqual(cfg.diting_bin, "diting")
        self.assertEqual(cfg.allowed_tools, DEFAULT_READ_ONLY_TOOLS)

        with self.assertRaises(ValueError):
            AgentConfig.from_env({"MAX_TOOL_CALLS": "99"})
        with self.assertRaises(ValueError):
            AgentConfig.from_env({"TOOL_TIMEOUT_SECONDS": "0.1"})


class McpHelpersTests(unittest.TestCase):
    def test_truncate_text_bounds_output(self) -> None:
        out = truncate_text("x" * 200, 60)
        self.assertLessEqual(len(out), 60)
        self.assertIn("truncated", out)

    def test_normalize_mcp_call_result_parses_json_text(self) -> None:
        payload = {"url": "https://example.com", "title": "Example", "content": "Hello"}
        res = normalize_mcp_call_result(
            "diting_fetch",
            {"content": [{"type": "text", "text": json.dumps(payload)}], "isError": False},
            max_chars=500,
        )
        self.assertFalse(res.is_error)
        self.assertEqual(res.raw_payload, payload)

    def test_default_allowlist_blocks_write_tools(self) -> None:
        selected = filter_allowed_tools(_sample_tools(), DEFAULT_READ_ONLY_TOOLS)
        names = [t.name for t in selected]
        self.assertEqual(names, ["diting_search", "diting_fetch"])
        self.assertNotIn("diting_download", names)


class CitationLedgerTests(unittest.TestCase):
    def test_deduplicates_and_prioritizes_fetched_pages(self) -> None:
        ledger = CitationLedger()
        ledger.record_tool_result(
            "diting_search",
            {"q": "rust browser"},
            {
                "results": [
                    {"url": "https://example.org/a", "title": "Search Snippet A"},
                    {"url": "https://example.org/b", "title": "Search Snippet B"},
                ]
            },
        )
        ledger.record_tool_result(
            "diting_fetch",
            {"url": "https://example.org/b"},
            {
                "url": "https://example.org/b",
                "title": "Full Page B",
                "tier": "browser",
                "content_hash": "3a45e02f",
            },
        )
        sources = ledger.sources
        self.assertEqual([s.url for s in sources], ["https://example.org/b", "https://example.org/a"])
        self.assertEqual(sources[0].tier, "browser")
        self.assertEqual(sources[0].content_hash, "3a45e02f")
        md = ledger.format_markdown()
        self.assertIn("[Full Page B](https://example.org/b) (diting_fetch, browser)", md)


class AgentLoopTests(unittest.TestCase):
    def test_multi_step_search_then_fetch_produces_verified_sources(self) -> None:
        search_payload = {
            "results": [{"url": "https://example.com/docs", "title": "Docs Home"}]
        }
        fetch_payload = {
            "final_url": "https://example.com/docs",
            "title": "Docs Home",
            "content": "Zero-Chromium engine notes [1]",
            "receipt": {"tier": "static", "content_hash": "sha256:123"},
        }
        backend = FakeMcpBackend(
            _sample_tools(),
            {
                "diting_search": McpToolResult(
                    "diting_search", json.dumps(search_payload), False, search_payload
                ),
                "diting_fetch": McpToolResult(
                    "diting_fetch", json.dumps(fetch_payload), False, fetch_payload
                ),
            },
        )
        llm = FakeLlmClient(
            [
                _completion(tool_calls=[_tool_call("c1", "diting_search", '{"q":"diting"}')]),
                _completion(
                    tool_calls=[
                        _tool_call(
                            "c2",
                            "diting_fetch",
                            '{"url":"https://example.com/docs","format":"citations"}',
                        )
                    ]
                ),
                _completion(content="Diting runs without Chromium using Rust + V8."),
            ]
        )
        cfg = AgentConfig.from_env({"MAX_TOOL_CALLS": "4"})

        report = asyncio.run(
            run_research("How does Diting work?", config=cfg, mcp_backend=backend, llm_client=llm)
        )
        self.assertEqual(report.tool_calls_used, 2)
        self.assertEqual(len(report.sources), 1)
        self.assertEqual(report.sources[0].tier, "static")
        md = report.to_markdown()
        self.assertIn("## Verified Sources", md)
        self.assertIn("https://example.com/docs", md)

    def test_budget_exhaustion_disables_tools_for_final_turn(self) -> None:
        backend = FakeMcpBackend(
            _sample_tools(),
            {
                "diting_search": McpToolResult(
                    "diting_search", '{"results":[]}', False, {"results": []}
                )
            },
        )
        llm = FakeLlmClient(
            [
                _completion(tool_calls=[_tool_call("c1", "diting_search", '{"q":"test"}')]),
                _completion(content="Synthesized answer within budget."),
            ]
        )
        cfg = AgentConfig.from_env({"MAX_TOOL_CALLS": "1"})

        report = asyncio.run(
            run_research("Quick lookup", config=cfg, mcp_backend=backend, llm_client=llm)
        )
        self.assertEqual(report.tool_calls_used, 1)
        self.assertEqual(report.answer, "Synthesized answer within budget.")
        self.assertIsNotNone(llm.requests[0]["tools"])
        self.assertIsNone(llm.requests[1]["tools"])

    def test_disallowed_tool_and_bad_json_are_safely_rejected(self) -> None:
        backend = FakeMcpBackend(_sample_tools(), {})
        llm = FakeLlmClient(
            [
                _completion(
                    tool_calls=[
                        _tool_call("c1", "diting_download", '{"url":"https://example.com/a.bin"}'),
                        _tool_call("c2", "diting_search", "{not-json"),
                    ]
                ),
                _completion(content="Recovered gracefully."),
            ]
        )
        cfg = AgentConfig.from_env({"MAX_TOOL_CALLS": "3"})

        report = asyncio.run(
            run_research("Test safety", config=cfg, mcp_backend=backend, llm_client=llm)
        )
        self.assertEqual(backend.calls, [])
        self.assertEqual(report.tool_calls_used, 2)
        self.assertTrue(all(entry.is_error for entry in report.trace))


if __name__ == "__main__":
    unittest.main()
