"""Offline unit tests for the B2B Lead & Technical Intelligence MCP Agent."""

from __future__ import annotations

import asyncio
import json
import unittest
from types import SimpleNamespace

import b2b_lead_research_mcp_agent as agent


class _FakeMCPSession:
    def __init__(self):
        self.calls: list[tuple[str, dict]] = []

    async def list_tools(self, cursor=None):
        if cursor is None:
            return SimpleNamespace(
                tools=[
                    SimpleNamespace(
                        name="chenzhiwei951/company-lead-tech-enricher",
                        description="Enrich a company domain.",
                        inputSchema={
                            "type": "object",
                            "properties": {"domains": {"type": "array"}},
                            "required": ["domains"],
                        },
                    )
                ],
                nextCursor=None,
            )
        raise AssertionError("Unexpected pagination cursor")

    async def call_tool(self, name: str, arguments: dict):
        self.calls.append((name, arguments))
        return SimpleNamespace(
            isError=False,
            structuredContent={"domain": arguments["domains"][0], "tech": ["Next.js", "Stripe"]},
        )


class _FakeOpenAIClient:
    def __init__(self, responses):
        self._responses = list(responses)
        self.requests: list[dict] = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    async def _create(self, **kwargs):
        self.requests.append(kwargs)
        return self._responses.pop(0)


class TestB2BLeadResearchMCPAgent(unittest.TestCase):
    def test_validate_server_url_accepts_https_and_loopback(self):
        self.assertEqual(
            agent.validate_server_url("https://mcp.apify.com/?tools=foo"),
            "https://mcp.apify.com/?tools=foo",
        )
        self.assertEqual(
            agent.validate_server_url("http://localhost:8080/mcp"),
            "http://localhost:8080/mcp",
        )
        self.assertEqual(
            agent.validate_server_url("http://127.0.0.1:9000/mcp"),
            "http://127.0.0.1:9000/mcp",
        )

    def test_validate_server_url_rejects_remote_http_and_bad_schemes(self):
        with self.assertRaises(ValueError):
            agent.validate_server_url("http://example.com/mcp")
        with self.assertRaises(ValueError):
            agent.validate_server_url("file:///etc/passwd")

    def test_build_auth_headers_and_preset_prompt(self):
        self.assertEqual(agent.build_auth_headers(None), {})
        self.assertEqual(agent.build_auth_headers("  "), {})
        self.assertEqual(agent.build_auth_headers("tok_123"), {"Authorization": "Bearer tok_123"})

        prompt = agent.build_prompt(None, preset="enrich-domain", target="stripe.com")
        self.assertIn("stripe.com", prompt)
        self.assertIn("Markdown table", prompt)

        with self.assertRaises(ValueError):
            agent.build_prompt(None, preset="enrich-domain", target=None)

    def test_convert_mcp_tools_sanitizes_slashes_and_deduplicates(self):
        t1 = SimpleNamespace(
            name="chenzhiwei951/company-lead-tech-enricher",
            description="Enrich domains with stack and contacts.",
            inputSchema={"type": "object", "properties": {"domains": {"type": "array"}}},
        )
        t2 = SimpleNamespace(
            name="chenzhiwei951_company-lead-tech-enricher",
            description="Duplicate sanitized name test.",
            inputSchema={"type": "object", "properties": {}},
        )
        t_invalid = SimpleNamespace(
            name="bad_schema",
            description="Non-object input schema.",
            inputSchema={"type": "string"},
        )

        openai_tools, name_map = agent.convert_mcp_tools([t1, t2, t_invalid])
        self.assertEqual(len(openai_tools), 2)
        self.assertEqual(openai_tools[0]["function"]["name"], "chenzhiwei951_company-lead-tech-enricher")
        self.assertEqual(openai_tools[1]["function"]["name"], "chenzhiwei951_company-lead-tech-enricher_2")
        self.assertEqual(
            name_map["chenzhiwei951_company-lead-tech-enricher"],
            "chenzhiwei951/company-lead-tech-enricher",
        )
        self.assertEqual(
            name_map["chenzhiwei951_company-lead-tech-enricher_2"],
            "chenzhiwei951_company-lead-tech-enricher",
        )

    def test_extract_tool_result_text_prefers_structured_and_truncates(self):
        res_struct = SimpleNamespace(structuredContent={"domain": "stripe.com", "stack": ["React"]})
        self.assertIn('"stripe.com"', agent.extract_tool_result_text(res_struct))

        res_blocks = SimpleNamespace(
            structuredContent=None,
            content=[
                SimpleNamespace(type="text", text="A" * 100),
                SimpleNamespace(type="image", data=b"binary"),
            ],
        )
        out = agent.extract_tool_result_text(res_blocks, max_chars=40)
        self.assertTrue(out.startswith("A" * 40))
        self.assertIn("[truncated", out)

    def test_run_agent_loop_dispatches_tool_and_enforces_budget(self):
        tc1 = SimpleNamespace(
            id="call_1",
            function=SimpleNamespace(
                name="chenzhiwei951_company-lead-tech-enricher",
                arguments=json.dumps({"domains": ["linear.app"]}),
            ),
        )
        tc2 = SimpleNamespace(
            id="call_2",
            function=SimpleNamespace(
                name="chenzhiwei951_company-lead-tech-enricher",
                arguments=json.dumps({"domains": ["vercel.com"]}),
            ),
        )
        resp_turn1 = SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=None, tool_calls=[tc1, tc2]))]
        )
        resp_turn2 = SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(
                        content="## Research Brief\n- linear.app uses Next.js & Stripe.",
                        tool_calls=[],
                    )
                )
            ]
        )

        session = _FakeMCPSession()
        openai_client = _FakeOpenAIClient([resp_turn1, resp_turn2])

        result = asyncio.run(
            agent.run_agent_loop(
                session=session,
                openai_client=openai_client,
                prompt="Enrich linear.app",
                max_tool_calls=1,
            )
        )

        self.assertEqual(len(session.calls), 1)
        self.assertEqual(
            session.calls[0],
            ("chenzhiwei951/company-lead-tech-enricher", {"domains": ["linear.app"]}),
        )
        self.assertEqual(result["trace"][0]["status"], "ok")
        self.assertEqual(result["trace"][1]["status"], "budget_exceeded")
        self.assertIn("linear.app", result["answer"])
        self.assertNotIn("tools", openai_client.requests[1])


if __name__ == "__main__":
    unittest.main()
