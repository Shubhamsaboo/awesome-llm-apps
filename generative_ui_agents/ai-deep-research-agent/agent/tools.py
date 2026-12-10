"""
Web search tools for Deep Research Agent

Uses Tavily by default, with an optional Context.dev provider for search Highlights.

The research() tool wraps an internal Deep Agent that runs in a separate thread
to prevent subagent text from leaking to the frontend via LangChain callback propagation.
"""

import os
from typing import Any
from concurrent.futures import ThreadPoolExecutor
from threading import Lock
from langchain_core.tools import tool
from langchain_core.messages import AIMessage, HumanMessage
from tavily import TavilyClient
from context.dev import APIStatusError, ContextDev, DefaultHttpxClient
from urllib.parse import urlsplit


def selected_search_provider() -> str:
    provider = os.environ.get("WEB_SEARCH_PROVIDER", "tavily").strip().lower()
    if provider not in {"tavily", "context"}:
        raise ValueError("WEB_SEARCH_PROVIDER must be tavily or context")
    return provider


class _ContextHttpClient(DefaultHttpxClient):
    def send(self, *args, **kwargs):
        # Remove transport diagnostics before the SDK can log a credential-bearing traceback.
        try:
            response = super().send(*args, **kwargs)
        except Exception:
            response = None
        if response is None:
            raise ConnectionError("Context.dev request failed")
        return response


def _context_search(query: str, max_results: int) -> list[dict[str, Any]]:
    def failed(message):
        return [{"error": message, "query": query}]

    key = os.environ.get("CONTEXT_DEV_API_KEY", "").strip()
    if not key:
        return failed("CONTEXT_DEV_API_KEY not set")
    if not query.strip() or len(query.strip()) > 500:
        return failed("Context.dev search queries must contain 1–500 characters")
    if (
        isinstance(max_results, bool)
        or not isinstance(max_results, int)
        or not 1 <= max_results <= 100
    ):
        return failed("Context.dev max_results must be an integer between 1 and 100")
    try:
        with ContextDev(
            api_key=key,
            base_url="https://api.context.dev/v1",
            timeout=20.0,
            max_retries=0,
            http_client=_ContextHttpClient(follow_redirects=False),
        ) as client:
            data = client.web.search(
                query=query.strip(),
                num_results=max_results,
                highlights_options={"enabled": True, "max_characters": 3000},
                timeout_opts={"milliseconds": 15000, "behavior": "fail"},
            ).model_dump(warnings=False)
    except APIStatusError as error:
        return failed(f"Context.dev search failed (HTTP {error.status_code})")
    except Exception:
        return failed(
            "Context.dev search failed; check the connection and provider configuration"
        )

    if (
        not isinstance(data, dict)
        or (data.get("partial") is not None and data["partial"] is not False)
        or not isinstance(data.get("results"), list)
    ):
        return failed("Context.dev returned incomplete or invalid search results")
    sources = []
    for row in data["results"]:
        if not isinstance(row, dict) or not isinstance(row.get("url"), str):
            continue
        try:
            url = urlsplit(row["url"])
            readable = (
                url.scheme in {"https", "http"}
                and url.hostname
                and not (url.username or url.password)
            )
        except ValueError:
            readable = False
        if not readable:
            continue
        highlights = row.get("highlights")
        passages = (
            highlights.get("highlights")
            if isinstance(highlights, dict) and highlights.get("code") == "SUCCESS"
            else None
        )
        content = (
            "\n".join(passages).strip()
            if isinstance(passages, list) and all(isinstance(x, str) for x in passages)
            else ""
        )
        if not content:
            content = (
                row.get("description")
                if isinstance(row.get("description"), str)
                else ""
            )
        if content.strip():
            sources.append(
                {
                    "url": row["url"],
                    "title": (
                        row.get("title") if isinstance(row.get("title"), str) else ""
                    ),
                    "content": content[:3000],
                }
            )
    return sources[:max_results]


def _do_internet_search(query: str, max_results: int = 5) -> list[dict[str, Any]]:
    """Core search logic - callable as regular function.

    Args:
        query: The search query string
        max_results: Maximum number of results to return (default: 5)

    Returns:
        List of dicts with url, title, and content for each result
    """
    try:
        provider = selected_search_provider()
    except ValueError as error:
        return [{"error": str(error), "query": query}]
    if provider == "context":
        return _context_search(query, max_results)

    print(f"[TOOL] internet_search: query='{query}', max_results={max_results}")

    try:
        # A missing key is reported like any other failed search.
        tavily_key = os.environ.get("TAVILY_API_KEY")
        if not tavily_key:
            raise RuntimeError("TAVILY_API_KEY not set")
        client = TavilyClient(api_key=tavily_key)
        results = client.search(
            query=query,
            max_results=max_results,
            include_raw_content=False,  # Disable raw content for performance
            topic="general",
        )

        # Format results for agent consumption
        formatted_results = []
        for r in results.get("results", []):
            formatted_results.append(
                {
                    "url": r.get("url", ""),
                    "title": r.get("title", ""),
                    "content": (r.get("content") or "")[
                        :3000
                    ],  # Truncate to 3000 chars
                }
            )

        print(f"[TOOL] internet_search: found {len(formatted_results)} results")
        return formatted_results

    except Exception as e:
        print(f"[TOOL] internet_search error: {e}")
        return [{"error": str(e), "query": query}]


def _final_text(result: Any) -> str:
    """Text of the sub-agent's last AI message, or "" if it has none."""
    messages = result.get("messages") if isinstance(result, dict) else None
    last = next((m for m in reversed(messages or []) if isinstance(m, AIMessage)), None)
    content = last.content if last is not None else ""
    if isinstance(content, list):
        content = "".join(
            block.get("text", "") if isinstance(block, dict) else str(block)
            for block in content
        )
    return content.strip() if isinstance(content, str) else ""


@tool
def internet_search(query: str, max_results: int = 5) -> list[dict[str, Any]]:
    """Search the web and return results with content.

    Use this tool to find relevant web pages about a topic.
    Returns source URLs and bounded search excerpts for analysis.

    Args:
        query: The search query string
        max_results: Maximum number of results to return (default: 5)

    Returns:
        List of dicts with url, title, and content for each result
    """
    return _do_internet_search(query, max_results)


@tool
def research(query: str) -> dict:
    """
    Research a topic using web search. Returns structured data with sources.

    This tool creates an internal Deep Agent that runs in a SEPARATE THREAD to prevent
    LangChain callback propagation. The thread has isolated execution context, so the
    internal agent's events don't leak to the parent's astream_events() stream.

    Args:
        query: The research query/topic to investigate

    Returns:
        dict: {
            "summary": str - Prose summary of findings,
            "sources": list[dict] - [{url, title, content, status}, ...]
        }
    """
    print(f"[TOOL] research: query='{query}' (using thread isolation)")

    from deepagents import create_deep_agent
    from langchain_openai import ChatOpenAI

    def _run_research_isolated():
        """
        Runs in separate thread with no inherited LangChain context.
        This breaks callback propagation at the OS level.
        """
        # Capture internet_search results
        search_results = []
        search_lock = Lock()
        search_attempted = False

        # Wrapper to capture results while passing through to agent
        def internet_search_tracked(query: str, max_results: int = 5):
            """Search the web and return results with content.

            Args:
                query: The search query string
                max_results: Maximum number of results to return (default: 5)

            Returns:
                List of dicts with url, title, and content for each result
            """
            nonlocal search_attempted
            with search_lock:
                if search_attempted:
                    return [{"error": "The one-search budget is exhausted. Summarize the results already returned."}]
                search_attempted = True
            results = _do_internet_search(query, max_results)
            search_results.extend(results)
            return results

        model_name = os.environ.get("OPENAI_MODEL", "gpt-5.5")
        llm = ChatOpenAI(
            model=model_name,
            temperature=0.7,
            api_key=os.environ.get("OPENAI_API_KEY"),
        )

        # System prompt for the internal researcher
        researcher_prompt = """You are a Research Specialist.

Use internet_search to find information. Return a prose summary of findings.

Rules:
- Call internet_search ONCE with a focused query
- Analyze the returned content
- Return a brief summary (2-3 sentences) of key findings
- No JSON, no code blocks, just prose"""

        research_agent = create_deep_agent(
            model=llm,
            system_prompt=researcher_prompt,
            tools=[internet_search_tracked],  # Use tracked version
            # No middleware - this runs in isolated thread
        )

        # Run in isolated thread context - no callback inheritance possible
        result = research_agent.invoke({"messages": [HumanMessage(content=query)]})

        summary = _final_text(result) or "The research returned no findings."

        # Format sources for frontend; a failed search is listed as a failed source.
        sources = []
        for r in search_results:
            if r.get("error"):
                source = {
                    "url": "",
                    "title": f"Search failed: {r.get('query', '')}",
                    "content": r["error"],
                    "status": "failed",
                }
            elif "url" in r:
                source = {
                    "url": r["url"],
                    "title": r.get("title", ""),
                    "content": r.get("content", "")[:3000],  # Include content preview
                    "status": "found",
                }
            else:
                continue
            sources.append(source)

        return {"summary": summary, "sources": sources}

    # Run in thread pool to isolate from parent async context
    # This blocks the tool execution until research completes, which is acceptable
    with ThreadPoolExecutor(max_workers=1) as executor:
        future = executor.submit(_run_research_isolated)
        result = future.result()  # Blocks until complete

    print(f"[TOOL] research: completed with {len(result['sources'])} sources")
    return result
