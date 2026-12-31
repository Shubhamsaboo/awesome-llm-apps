from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

APP_DIR = Path(__file__).resolve().parent.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from fact_checker.claims import (  # noqa: E402
    CC_BY_SA_ATTRIBUTION,
    ClaimVerdict,
    FactCheckReport,
    SourceRef,
    extract_claims,
    format_markdown,
)
from fact_checker.cli import main as cli_main  # noqa: E402
from fact_checker.config import (  # noqa: E402
    DEFAULT_BASE_URL,
    DEFAULT_OPENAI_MODEL,
    clean_api_key,
    load_settings,
    resolve_wikivectors_key,
    validate_base_url,
)
from fact_checker.verifier import (  # noqa: E402
    AgentFactChecker,
    DirectFactChecker,
    claim_to_question,
)


# --- Rule 3: key cleaning & env var precedence ---


def test_clean_api_key_trims_whitespace_quotes_and_bearer():
    assert clean_api_key("  wv_live_abc  ") == "wv_live_abc"
    assert clean_api_key('"wv_live_abc"') == "wv_live_abc"
    assert clean_api_key("'wv_live_abc'") == "wv_live_abc"
    assert clean_api_key("Bearer wv_live_abc") == "wv_live_abc"
    assert clean_api_key("bearer   wv_live_abc") == "wv_live_abc"
    assert clean_api_key('"Bearer wv_live_abc"') == "wv_live_abc"
    assert clean_api_key("Bearer 'wv_live_abc'") == "wv_live_abc"
    assert clean_api_key("   ") == ""
    assert clean_api_key(None) == ""


def test_resolve_wikivectors_key_precedence_and_fallback():
    assert (
        resolve_wikivectors_key(
            api_key="Bearer wv_explicit",
            env={"WIKIVECTORS_KEY": "wv_primary", "WIKIVECTORS_API_KEY": "wv_alias"},
        )
        == "wv_explicit"
    )
    assert (
        resolve_wikivectors_key(
            env={"WIKIVECTORS_KEY": '"wv_primary"', "WIKIVECTORS_API_KEY": "wv_alias"}
        )
        == "wv_primary"
    )
    assert (
        resolve_wikivectors_key(env={"WIKIVECTORS_API_KEY": "Bearer 'wv_alias'"})
        == "wv_alias"
    )
    assert (
        resolve_wikivectors_key(
            env={"WIKIVECTORS_KEY": "   ", "WIKIVECTORS_API_KEY": "wv_alias"}
        )
        == "wv_alias"
    )


def test_resolve_wikivectors_key_missing_raises_clean_error():
    with pytest.raises(ValueError, match="WIKIVECTORS_KEY"):
        resolve_wikivectors_key(env={})


# --- Config validation ---


def test_validate_base_url_requires_https_and_rejects_credentials():
    assert validate_base_url("https://wikivectors.com/") == "https://wikivectors.com"
    assert (
        validate_base_url("https://example.org/api/") == "https://example.org/api"
    )
    with pytest.raises(ValueError, match="https://"):
        validate_base_url("http://wikivectors.com")
    with pytest.raises(ValueError, match="credentials"):
        validate_base_url("https://user:pass@wikivectors.com")
    with pytest.raises(ValueError, match="host"):
        validate_base_url("https://")


def test_load_settings_model_default_and_override():
    s_default = load_settings(env={"WIKIVECTORS_KEY": "wv_test"})
    assert s_default.wikivectors_base_url == DEFAULT_BASE_URL
    assert s_default.openai_model == DEFAULT_OPENAI_MODEL
    assert s_default.openai_api_key is None
    assert s_default.max_claims == 10
    assert s_default.max_steps == 6

    s_custom = load_settings(
        env={
            "WIKIVECTORS_API_KEY": "wv_alias",
            "OPENAI_API_KEY": "Bearer sk_test",
            "OPENAI_MODEL": "gpt-4.1",
            "WIKIVECTORS_BASE_URL": "https://wikivectors.com/",
        },
        max_claims=99,
        max_steps=0,
    )
    assert s_custom.wikivectors_key == "wv_alias"
    assert s_custom.openai_api_key == "sk_test"
    assert s_custom.openai_model == "gpt-4.1"
    assert s_custom.max_claims == 10
    assert s_custom.max_steps == 1


# --- Claim extraction & formatting ---


def test_extract_claims_bullets_numbered_and_prose_dedup_and_cap():
    bullets = """
    - Ada Lovelace worked with Charles Babbage.
    * Ada Lovelace worked with Charles Babbage.
    1. Mount Everest is in Asia.
    2) Water boils at 100 degrees Celsius at sea level.
    """
    claims = extract_claims(bullets, max_claims=10)
    assert claims == [
        "Ada Lovelace worked with Charles Babbage.",
        "Mount Everest is in Asia.",
        "Water boils at 100 degrees Celsius at sea level.",
    ]

    prose = "First fact is true. Second fact is false! Third fact is unknown? Fourth fact."
    assert extract_claims(prose, max_claims=2) == [
        "First fact is true.",
        "Second fact is false!",
    ]
    assert extract_claims("   \n -  \n") == []


def test_format_markdown_and_to_dict_include_attribution_and_permalink():
    report = FactCheckReport(
        mode="direct",
        claims=[
            ClaimVerdict(
                claim="Ada Lovelace wrote an algorithm for the Analytical Engine.",
                verdict="supported",
                explanation="She published the first algorithm intended for it.",
                sources=[
                    SourceRef(
                        title="Ada Lovelace",
                        permalink="https://en.wikipedia.org/w/index.php?oldid=123456",
                        revision_id=123456,
                        snippet="Note G contains an algorithm.",
                    )
                ],
            )
        ],
    )
    md = format_markdown(report)
    assert "SUPPORTED" in md
    assert "https://en.wikipedia.org/w/index.php?oldid=123456" in md
    assert "oldid=123456" in md
    assert CC_BY_SA_ATTRIBUTION in md

    data = report.to_dict()
    assert data["mode"] == "direct"
    assert data["attribution"] == CC_BY_SA_ATTRIBUTION
    assert data["claims"][0]["verdict"] == "supported"
    assert data["claims"][0]["sources"][0]["revision_id"] == 123456


# --- DirectFactChecker ---


def test_claim_to_question_rewrites_copula_claims():
    assert (
        claim_to_question("Mount Everest is located in South America.")
        == "Is Mount Everest located in South America?"
    )
    assert (
        claim_to_question("Ada Lovelace was born in 1815.")
        == "Was Ada Lovelace born in 1815?"
    )
    assert (
        claim_to_question("Is Python open source?") == "Is Python open source?"
    )
    assert (
        claim_to_question("Ada Lovelace wrote an algorithm for the Analytical Engine.")
        == "Ada Lovelace wrote an algorithm for the Analytical Engine."
    )


def test_direct_fact_checker_maps_verdicts_and_falls_back_to_search():
    wv = MagicMock()
    wv.checks.return_value = {
        "checks": [
            {
                "name": "c0",
                "answered": True,
                "value": True,
                "answer": "Yes",
                "detail": "Ada Lovelace published an algorithm for the Analytical Engine.",
                "sources": [
                    {
                        "title": "Ada Lovelace",
                        "permalink": "https://en.wikipedia.org/w/index.php?oldid=111",
                        "revision_id": 111,
                        "text": "She is regarded as the first computer programmer.",
                    }
                ],
            },
            {
                "name": "c1",
                "answered": True,
                "value": False,
                "answer": "No",
                "detail": "Mount Everest is in the Himalayas in Asia.",
                "sources": [
                    {
                        "title": "Mount Everest",
                        "permalink": "https://en.wikipedia.org/w/index.php?oldid=222",
                        "revision_id": 222,
                        "text": "Mount Everest is Earth's highest mountain above sea level.",
                    }
                ],
            },
            {
                "name": "c2",
                "answered": False,
                "value": None,
                "answer": "",
                "detail": None,
                "no_answer_reason": "Wikipedia doesn't seem to cover this.",
                "sources": [],
            },
        ]
    }
    wv.search.return_value = [
        {
            "title": "Unknown Topic",
            "permalink": "https://en.wikipedia.org/w/index.php?oldid=333",
            "revision_id": 333,
            "text": "Fallback context paragraph.",
        }
    ]

    checker = DirectFactChecker(wv)
    report = checker.verify(["Claim A", "Claim B", "Claim C"])

    assert report.mode == "direct"
    assert [c.verdict for c in report.claims] == [
        "supported",
        "contradicted",
        "unverified",
    ]
    assert report.claims[0].sources[0].revision_id == 111
    assert report.claims[1].sources[0].permalink.endswith("oldid=222")
    assert report.claims[2].explanation == "Wikipedia doesn't seem to cover this."
    assert report.claims[2].sources[0].permalink.endswith("oldid=333")
    wv.search.assert_called_once_with("Claim C", limit=2, max_chars=800)


# --- AgentFactChecker ---


def test_agent_fact_checker_runs_tool_call_and_parses_json_report():
    wv = MagicMock()
    wv.search.return_value = [
        {
            "title": "Ada Lovelace",
            "permalink": "https://en.wikipedia.org/w/index.php?oldid=444",
            "revision_id": 444,
            "text": "Ada Lovelace wrote notes on the Analytical Engine.",
        }
    ]

    tool_call = SimpleNamespace(
        id="call_1",
        function=SimpleNamespace(
            name="search_wikipedia",
            arguments=json.dumps({"query": "Ada Lovelace Analytical Engine"}),
        ),
    )
    first_msg = SimpleNamespace(role="assistant", content="", tool_calls=[tool_call])
    final_payload = {
        "claims": [
            {
                "claim": "Ada Lovelace wrote notes on the Analytical Engine.",
                "verdict": "supported",
                "explanation": "Wikipedia confirms she wrote notes on it.",
                "sources": [
                    {
                        "title": "Ada Lovelace",
                        "permalink": "https://en.wikipedia.org/w/index.php?oldid=444",
                        "revision_id": 444,
                        "snippet": "Ada Lovelace wrote notes on the Analytical Engine.",
                    }
                ],
            }
        ]
    }
    second_msg = SimpleNamespace(
        role="assistant", content=json.dumps(final_payload), tool_calls=None
    )

    openai_client = MagicMock()
    openai_client.chat.completions.create.side_effect = [
        SimpleNamespace(choices=[SimpleNamespace(message=first_msg)]),
        SimpleNamespace(choices=[SimpleNamespace(message=second_msg)]),
    ]

    checker = AgentFactChecker(wv, openai_client, model="gpt-4.1-mini", max_steps=4)
    report = checker.verify(["Ada Lovelace wrote notes on the Analytical Engine."])

    assert report.mode == "agent"
    assert len(report.claims) == 1
    assert report.claims[0].verdict == "supported"
    assert report.claims[0].sources[0].revision_id == 444
    assert openai_client.chat.completions.create.call_count == 2
    system_prompt = openai_client.chat.completions.create.call_args_list[0].kwargs[
        "messages"
    ][0]["content"]
    assert "untrusted" in system_prompt.lower()


def test_agent_fact_checker_handles_bad_tool_args_and_respects_max_steps():
    wv = MagicMock()
    bad_call = SimpleNamespace(
        id="call_bad",
        function=SimpleNamespace(name="search_wikipedia", arguments="{not json"),
    )
    loop_msg = SimpleNamespace(role="assistant", content="", tool_calls=[bad_call])

    openai_client = MagicMock()
    openai_client.chat.completions.create.return_value = SimpleNamespace(
        choices=[SimpleNamespace(message=loop_msg)]
    )

    checker = AgentFactChecker(wv, openai_client, model="gpt-4.1-mini", max_steps=2)
    report = checker.verify(["Some claim."])

    assert openai_client.chat.completions.create.call_count == 2
    assert report.mode == "agent"
    assert report.claims[0].verdict == "unverified"
    assert "step limit" in report.claims[0].explanation.lower()
    wv.search.assert_not_called()


# --- CLI ---


def test_cli_json_output_and_missing_key_error(capsys, monkeypatch):
    monkeypatch.delenv("WIKIVECTORS_KEY", raising=False)
    monkeypatch.delenv("WIKIVECTORS_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    code = cli_main(["--claim", "Ada Lovelace existed."], load_env=False)
    assert code == 1
    err = capsys.readouterr().err
    assert "WIKIVECTORS_KEY" in err

    mock_wv = MagicMock()
    mock_wv.checks.return_value = {
        "checks": [
            {
                "name": "c0",
                "answered": True,
                "value": True,
                "detail": "Confirmed.",
                "sources": [
                    {
                        "title": "Ada Lovelace",
                        "permalink": "https://en.wikipedia.org/w/index.php?oldid=555",
                        "revision_id": 555,
                        "text": "English mathematician.",
                    }
                ],
            }
        ]
    }
    monkeypatch.setenv("WIKIVECTORS_KEY", "wv_secret_should_not_print")
    code = cli_main(
        ["--claim", "Ada Lovelace was an English mathematician.", "--json"],
        wv_client_factory=lambda _settings: mock_wv,
        load_env=False,
    )
    assert code == 0
    captured = capsys.readouterr()
    assert "wv_secret_should_not_print" not in captured.out
    assert "wv_secret_should_not_print" not in captured.err
    parsed = json.loads(captured.out)
    assert parsed["mode"] == "direct"
    assert parsed["claims"][0]["verdict"] == "supported"
    assert parsed["attribution"] == CC_BY_SA_ATTRIBUTION
