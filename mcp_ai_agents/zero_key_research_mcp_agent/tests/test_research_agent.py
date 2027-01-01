"""Offline unit and stdio-MCP integration tests for zero_key_research_mcp_agent."""

from __future__ import annotations

import sys
import textwrap

import pytest

from research_agent import (
    StdioMcpClient,
    extract_urls,
    plan_search,
    run_research,
    verify_citations,
)

MOCK_MCP_SERVER = textwrap.dedent(
    """
    import json, sys

    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        msg = json.loads(line)
        method = msg.get("method")
        req_id = msg.get("id")
        if method == "initialize":
            resp = {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "protocolVersion": "2024-11-05",
                    "serverInfo": {"name": "mock-laertes-search", "version": "0.1.0"},
                    "capabilities": {"tools": {}},
                },
            }
            sys.stdout.write(json.dumps(resp) + "\\n")
            sys.stdout.flush()
        elif method == "tools/call":
            args = msg["params"]["arguments"]
            query = args["query"]
            topic = args.get("topic", "all")
            text = (
                f"# Search Results ({topic})\\n"
                f"- Query: {query}\\n"
                f"- [ArXiv Study](https://arxiv.org/abs/2501.00001): Verified benchmark excerpt.\\n"
                f"- [Rust Crate](https://crates.io/crates/tokio): Async runtime reference.\\n"
            )
            resp = {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {"content": [{"type": "text", "text": text}], "isError": False},
            }
            sys.stdout.write(json.dumps(resp) + "\\n")
            sys.stdout.flush()
    """
).strip()


def test_plan_search_routes_science_and_code() -> None:
    sci = plan_search("Recent arxiv papers on GRPO code generation benchmarks")
    assert sci.topic == "science"
    assert "arxiv" in [k.lower() for k in sci.keywords]

    code = plan_search("How does Rust tokio crate handle HTTP RFC timeouts")
    assert code.topic == "code"
    assert "tokio" in [k.lower() for k in code.keywords]

    mixed = plan_search("General overview of distributed consensus")
    assert mixed.topic is None


def test_plan_search_clamps_budgets_and_rejects_empty() -> None:
    plan = plan_search("test query", max_bytes=9999999, max_results_per_source=99)
    assert plan.max_bytes == 200000
    assert plan.max_results_per_source == 20

    with pytest.raises(ValueError):
        plan_search("   ")


def test_citation_verification_detects_hallucinated_urls() -> None:
    evidence = (
        "Excerpts:\n"
        "- Paper: https://arxiv.org/abs/2501.00001\n"
        "- RFC: https://datatracker.ietf.org/doc/html/rfc9110\n"
    )
    good_answer = "According to https://arxiv.org/abs/2501.00001, the method works."
    audit_good = verify_citations(good_answer, evidence)
    assert audit_good.all_verified is True
    assert audit_good.verified_urls == ["https://arxiv.org/abs/2501.00001"]

    bad_answer = (
        "See https://arxiv.org/abs/2501.00001 and https://example.com/fabricated-link."
    )
    audit_bad = verify_citations(bad_answer, evidence)
    assert audit_bad.all_verified is False
    assert audit_bad.unverified_urls == ["https://example.com/fabricated-link"]


def test_extract_urls_strips_trailing_punctuation() -> None:
    urls = extract_urls("Visit (https://crates.io/crates/serde), and https://docs.rs/serde.")
    assert urls == ["https://crates.io/crates/serde", "https://docs.rs/serde"]


def test_stdio_mcp_roundtrip_and_end_to_end_research() -> None:
    cmd = [sys.executable, "-c", MOCK_MCP_SERVER]

    # Direct MCP client roundtrip
    with StdioMcpClient(cmd, timeout_seconds=10.0) as client:
        text = client.call_tool("search", {"query": "async rust", "topic": "code"})
    assert "https://crates.io/crates/tokio" in text

    # End-to-end search-only mode
    res_search = run_research(
        "Recent arxiv benchmark papers",
        mcp_command=cmd,
        search_only=True,
    )
    assert res_search["plan"]["topic"] == "science"
    assert res_search["answer"] is None
    assert "https://arxiv.org/abs/2501.00001" in res_search["evidence_urls"]

    # End-to-end synthesized mode with offline mock synthesizer
    res_full = run_research(
        "Recent arxiv benchmark papers",
        mcp_command=cmd,
        synthesizer=lambda q, ev: f"Summary for {q}: see https://arxiv.org/abs/2501.00001.",
    )
    assert res_full["citation_audit"]["all_verified"] is True
    assert res_full["citation_audit"]["verified_urls"] == ["https://arxiv.org/abs/2501.00001"]
