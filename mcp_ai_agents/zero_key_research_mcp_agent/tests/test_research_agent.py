"""Offline unit and stdio-MCP integration tests for zero_key_research_mcp_agent."""

from __future__ import annotations

import json
import shlex
import sys
import textwrap
import time

import pytest

import research_agent
from research_agent import (
    StdioMcpClient,
    extract_urls,
    main,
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
                    "serverInfo": {"name": "mock-search-mcp", "version": "0.1.0"},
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
                f"- [Wikipedia](https://en.wikipedia.org/wiki/Rust_(programming_language)): Language overview.\\n"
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

SILENT_MCP_SERVER = textwrap.dedent(
    """
    import time
    time.sleep(30)
    """
).strip()

NOISY_STDERR_MCP_SERVER = textwrap.dedent(
    """
    import json, sys

    # Emit 256 KB to stderr (well above standard 64 KB pipe buffers) before responding.
    sys.stderr.write("X" * (256 * 1024) + "\\n")
    sys.stderr.flush()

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
                    "serverInfo": {"name": "noisy-stderr-mcp", "version": "0.1.0"},
                    "capabilities": {"tools": {}},
                },
            }
            sys.stdout.write(json.dumps(resp) + "\\n")
            sys.stdout.flush()
        elif method == "tools/call":
            sys.stderr.write("Y" * (256 * 1024) + "\\n")
            sys.stderr.flush()
            resp = {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": "See https://arxiv.org/abs/2501.00001"}],
                    "isError": False,
                },
            }
            sys.stdout.write(json.dumps(resp) + "\\n")
            sys.stdout.flush()
    """
).strip()

FAILING_INIT_MCP_SERVER = textwrap.dedent(
    """
    import json, sys, time

    line = sys.stdin.readline()
    msg = json.loads(line)
    resp = {
        "jsonrpc": "2.0",
        "id": msg.get("id"),
        "error": {"code": -32000, "message": "init refused"},
    }
    sys.stdout.write(json.dumps(resp) + "\\n")
    sys.stdout.flush()
    # Stay alive until terminated by client cleanup.
    time.sleep(30)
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
    assert audit_good.missing_citations is False
    assert audit_good.verified_urls == ["https://arxiv.org/abs/2501.00001"]

    bad_answer = (
        "See https://arxiv.org/abs/2501.00001 and https://example.com/fabricated-link."
    )
    audit_bad = verify_citations(bad_answer, evidence)
    assert audit_bad.all_verified is False
    assert audit_bad.missing_citations is False
    assert audit_bad.unverified_urls == ["https://example.com/fabricated-link"]


def test_citation_verification_fails_on_zero_citations() -> None:
    evidence = "- Paper: https://arxiv.org/abs/2501.00001\n"
    answer_without_urls = "The method works well in practice without citing any link."
    audit = verify_citations(answer_without_urls, evidence)
    assert audit.all_verified is False
    assert audit.missing_citations is True
    assert audit.cited_urls == []
    assert audit.verified_urls == []
    assert audit.unverified_urls == []


def test_citation_verification_catches_schemeless_fabricated_urls() -> None:
    evidence = "- Paper: https://arxiv.org/abs/2501.00001\n"

    # Bare domain/path without scheme
    audit_path = verify_citations(
        "See https://arxiv.org/abs/2501.00001 and example.com/fake-study for details.",
        evidence,
    )
    assert audit_path.all_verified is False
    assert "example.com/fake-study" in audit_path.unverified_urls

    # www. domain without scheme
    audit_www = verify_citations(
        "See https://arxiv.org/abs/2501.00001 and www.fabricated-source.org.",
        evidence,
    )
    assert audit_www.all_verified is False
    assert "www.fabricated-source.org" in audit_www.unverified_urls

    # Markdown link without scheme
    audit_md = verify_citations(
        "See [paper](https://arxiv.org/abs/2501.00001) and [blog](fake.io/post).",
        evidence,
    )
    assert audit_md.all_verified is False
    assert "fake.io/post" in audit_md.unverified_urls

    # Normal code filenames and emails must not trigger false positives
    clean_answer = (
        "Edit research_agent.py, main.rs, deploy.sh, and Cargo.toml "
        "(contact dev@example.com); see https://arxiv.org/abs/2501.00001."
    )
    audit_clean = verify_citations(clean_answer, evidence)
    assert audit_clean.all_verified is True
    assert audit_clean.unverified_urls == []

    # Bare domain without path (unambiguous TLD) and protocol-relative URL must be caught
    audit_bare_domain = verify_citations(
        "According to fake-journal.org and //evil.com/leak, see https://arxiv.org/abs/2501.00001.",
        evidence,
    )
    assert audit_bare_domain.all_verified is False
    assert "fake-journal.org" in audit_bare_domain.unverified_urls
    assert "//evil.com/leak" in audit_bare_domain.unverified_urls


def test_extract_urls_preserves_balanced_parentheses_and_strips_punctuation() -> None:
    text = (
        "Visit (https://crates.io/crates/serde), "
        "https://docs.rs/serde., "
        "https://en.wikipedia.org/wiki/Rust_(programming_language), "
        "and [Rust Wiki](https://en.wikipedia.org/wiki/Rust_(programming_language))."
    )
    urls = extract_urls(text, include_schemeless=True)
    assert urls == [
        "https://crates.io/crates/serde",
        "https://docs.rs/serde",
        "https://en.wikipedia.org/wiki/Rust_(programming_language)",
    ]

    # Fabricated parenthesized suffix must not match truncated prefix
    evidence = "- https://en.wikipedia.org/wiki/Rust_(programming_language)\n"
    audit_exact = verify_citations(
        "See [Rust](https://en.wikipedia.org/wiki/Rust_(programming_language)).",
        evidence,
    )
    assert audit_exact.all_verified is True

    audit_wrong_suffix = verify_citations(
        "See [Fake](https://en.wikipedia.org/wiki/Rust_(fake_page)).",
        evidence,
    )
    assert audit_wrong_suffix.all_verified is False
    assert audit_wrong_suffix.unverified_urls == [
        "https://en.wikipedia.org/wiki/Rust_(fake_page)"
    ]


def test_stdio_mcp_enforces_timeout_on_silent_server() -> None:
    cmd = [sys.executable, "-c", SILENT_MCP_SERVER]
    started = time.monotonic()
    with pytest.raises(TimeoutError):
        with StdioMcpClient(cmd, timeout_seconds=0.5):
            pass
    elapsed = time.monotonic() - started
    assert elapsed < 3.5


def test_stdio_mcp_does_not_deadlock_on_256kb_stderr() -> None:
    cmd = [sys.executable, "-c", NOISY_STDERR_MCP_SERVER]
    with StdioMcpClient(cmd, timeout_seconds=5.0) as client:
        text = client.call_tool("search", {"query": "stderr test"})
    assert "https://arxiv.org/abs/2501.00001" in text


def test_stdio_mcp_cleans_up_child_when_initialize_fails() -> None:
    cmd = [sys.executable, "-c", FAILING_INIT_MCP_SERVER]
    client = StdioMcpClient(cmd, timeout_seconds=5.0)
    captured_procs: list[object] = []
    orig_popen = research_agent.subprocess.Popen

    def spy_popen(*args, **kwargs):
        proc = orig_popen(*args, **kwargs)
        captured_procs.append(proc)
        return proc

    original = research_agent.subprocess.Popen
    research_agent.subprocess.Popen = spy_popen
    try:
        with pytest.raises(RuntimeError, match="MCP JSON-RPC error"):
            with client:
                pass
    finally:
        research_agent.subprocess.Popen = original

    assert len(captured_procs) == 1
    proc = captured_procs[0]
    assert proc.poll() is not None
    assert client._proc is None


def test_stdio_mcp_roundtrip_and_end_to_end_research() -> None:
    cmd = [sys.executable, "-c", MOCK_MCP_SERVER]

    with StdioMcpClient(cmd, timeout_seconds=10.0) as client:
        text = client.call_tool("search", {"query": "async rust", "topic": "code"})
    assert "https://crates.io/crates/tokio" in text

    res_search = run_research(
        "Recent arxiv benchmark papers",
        mcp_command=cmd,
        search_only=True,
    )
    assert res_search["plan"]["topic"] == "science"
    assert res_search["answer"] is None
    assert "https://arxiv.org/abs/2501.00001" in res_search["evidence_urls"]

    res_full = run_research(
        "Recent arxiv benchmark papers",
        mcp_command=cmd,
        synthesizer=lambda q, ev: f"Summary for {q}: see https://arxiv.org/abs/2501.00001.",
    )
    assert res_full["citation_audit"]["all_verified"] is True
    assert res_full["citation_audit"]["verified_urls"] == ["https://arxiv.org/abs/2501.00001"]


def test_cli_json_and_text_modes_exit_nonzero_on_failed_audit(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    cmd = [sys.executable, "-c", MOCK_MCP_SERVER]
    monkeypatch.setenv("MCP_SEARCH_CMD", shlex.join(cmd))

    # 1. Fabricated URL in --json mode -> valid JSON on stdout, exit code 2
    monkeypatch.setattr(
        research_agent,
        "synthesize_with_openai_compat",
        lambda *a, **kw: "Claim from https://example.com/fabricated.",
    )
    rc_bad_json = main(["test query", "--json"])
    out_bad_json = json.loads(capsys.readouterr().out)
    assert rc_bad_json == 2
    assert out_bad_json["citation_audit"]["all_verified"] is False
    assert out_bad_json["citation_audit"]["unverified_urls"] == [
        "https://example.com/fabricated"
    ]

    # 2. Zero-citation answer in --json mode -> valid JSON on stdout, exit code 2
    monkeypatch.setattr(
        research_agent,
        "synthesize_with_openai_compat",
        lambda *a, **kw: "Summary with no URLs at all.",
    )
    rc_zero_json = main(["test query", "--json"])
    out_zero_json = json.loads(capsys.readouterr().out)
    assert rc_zero_json == 2
    assert out_zero_json["citation_audit"]["all_verified"] is False
    assert out_zero_json["citation_audit"]["missing_citations"] is True

    # 3. Zero-citation answer in plain text mode -> warning on stderr, exit code 2
    rc_zero_text = main(["test query"])
    captured = capsys.readouterr()
    assert rc_zero_text == 2
    assert "no citations" in captured.err.lower()

    # 4. Verified citation in --json mode -> exit code 0
    monkeypatch.setattr(
        research_agent,
        "synthesize_with_openai_compat",
        lambda *a, **kw: "Verified via https://arxiv.org/abs/2501.00001.",
    )
    rc_ok_json = main(["test query", "--json"])
    out_ok_json = json.loads(capsys.readouterr().out)
    assert rc_ok_json == 0
    assert out_ok_json["citation_audit"]["all_verified"] is True


def test_stdio_mcp_rejects_null_result_cleanly() -> None:
    null_result_server = textwrap.dedent(
        """
        import json, sys
        for line in sys.stdin:
            msg = json.loads(line)
            if msg.get("id") is not None:
                sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": msg["id"], "result": None}) + "\\n")
                sys.stdout.flush()
        """
    ).strip()
    with pytest.raises(RuntimeError, match="non-object result"):
        with StdioMcpClient([sys.executable, "-c", null_result_server], timeout_seconds=5.0):
            pass


def test_synthesize_rejects_non_http_base_url_and_null_content(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with pytest.raises(ValueError, match="http\\(s\\) URL"):
        research_agent.synthesize_with_openai_compat(
            "q", "ev", base_url="file:///etc/passwd", api_key="", model="m"
        )

    class _FakeResp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return None

        def read(self):
            return json.dumps({"choices": [{"message": {"content": None}}]}).encode("utf-8")

    monkeypatch.setattr(research_agent.urllib.request, "urlopen", lambda req, timeout=None: _FakeResp())
    with pytest.raises(RuntimeError, match="empty message content"):
        research_agent.synthesize_with_openai_compat(
            "q", "ev", base_url="http://127.0.0.1:11434/v1", api_key="", model="m"
        )


def test_dotenv_loading_and_empty_env_vars_do_not_break_help(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text('OPENAI_MODEL="custom-local-model"\n# comment\nRESEARCH_MAX_BYTES=8000\n')
    monkeypatch.delenv("OPENAI_MODEL", raising=False)
    monkeypatch.delenv("RESEARCH_MAX_BYTES", raising=False)
    research_agent.load_dotenv(env_file)
    assert research_agent.os.environ["OPENAI_MODEL"] == "custom-local-model"
    assert research_agent._env_int("RESEARCH_MAX_BYTES", 16000) == 8000

    # Empty env var must fall back cleanly instead of crashing --help
    monkeypatch.setenv("RESEARCH_MAX_BYTES", "")
    monkeypatch.setenv("RESEARCH_TIMEOUT_SECONDS", "")
    with pytest.raises(SystemExit) as exc:
        main(["--help"])
    assert exc.value.code == 0
