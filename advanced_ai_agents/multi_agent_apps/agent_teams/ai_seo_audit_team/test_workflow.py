"""Exercise the ADK runner, tool calls and structured handoffs without network access."""

import asyncio
import json
import sys
from pathlib import Path

from google.adk.models.google_llm import Gemini
from google.adk.models.llm_response import LlmResponse
from google.adk.runners import InMemoryRunner
from google.genai import types
from mcp import StdioServerParameters

from .agent import firecrawl_toolset, root_agent

URL = "https://example.org/guides"
KEYWORD = "orchard care"
TITLE = "A practical guide to pruning"
COMPETITOR = "https://example.net/pruning"


def test_audit_to_search_to_report(monkeypatch):
    # Replace only the server process. Exercise real MCP discovery, filtering and calls.
    fixture = Path(__file__).parent / "tests" / "fixture_server.py"
    monkeypatch.setattr(
        firecrawl_toolset.connection_params,
        "server_params",
        StdioServerParameters(command=sys.executable, args=[str(fixture)]),
    )
    page = {
        "audit_results": {
            "title_tag": TITLE, "meta_description": "Pruning advice",
            "primary_heading": "Orchard care", "content_summary": "Tree care",
            "link_counts": {"internal": 1},
        },
        "target_keywords": {"primary_keyword": KEYWORD, "search_intent": "informational"},
    }
    result = {"title": "Pruning tips", "url": COMPETITOR, "snippet": "Prune in winter."}
    serp = {
        "primary_keyword": KEYWORD,
        "top_10_results": [{**result, "rank": 1, "content_type": "guide"}],
    }

    async def respond(self, llm_request, stream=False):
        instruction = llm_request.config.system_instruction
        last = llm_request.contents[-1].parts[0]
        if "firecrawl_scrape" in llm_request.tools_dict:
            assert "unrelated_tool" not in llm_request.tools_dict
            if last.function_response:
                assert TITLE in str(last.function_response.response)
                assert URL in str(last.function_response.response)
                part = types.Part.from_text(text=json.dumps(page))
            else:
                part = types.Part.from_function_call(name="firecrawl_scrape", args={"url": URL})
        elif "perform_google_search" in llm_request.tools_dict:
            assert KEYWORD in instruction and TITLE in instruction
            if last.function_response:
                assert COMPETITOR in str(last.function_response.response)
                part = types.Part.from_text(text=json.dumps(serp))
            else:
                part = types.Part.from_function_call(
                    name="perform_google_search", args={"request": KEYWORD}
                )
        elif last.text == KEYWORD:
            part = types.Part.from_text(text=json.dumps({"query": KEYWORD, "results": [result]}))
        else:
            assert TITLE in instruction and COMPETITOR in instruction
            part = types.Part.from_text(text="# SEO Audit Report")
        yield LlmResponse(content=types.Content(role="model", parts=[part]))

    monkeypatch.setattr(Gemini, "generate_content_async", respond)

    async def run():
        async with InMemoryRunner(agent=root_agent, app_name="ai_seo_audit_team") as runner:
            session = await runner.session_service.create_session(app_name=runner.app_name, user_id="test")
            message = types.Content(role="user", parts=[types.Part.from_text(text=f"Audit {URL}")])
            events = [event async for event in runner.run_async(
                user_id="test", session_id=session.id, new_message=message
            )]
            assert events[-1].author == "OptimizationAdvisorAgent"
            assert events[-1].content.parts[0].text == "# SEO Audit Report"

    asyncio.run(run())
