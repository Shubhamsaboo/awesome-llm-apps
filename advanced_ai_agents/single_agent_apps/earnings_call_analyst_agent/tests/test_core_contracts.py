import pytest

from earnings_call_analyst_agent.schemas import (
    InsightEvent,
    ResearchDocument,
    ResearchPack,
    TranscriptSegment,
    VideoMetadata,
)
from earnings_call_analyst_agent.adk_runtime import (
    _ensure_google_api_key_alias,
    adk_auth_mode,
    has_adk_credentials,
    parse_json_object,
)
from earnings_call_analyst_agent.agent import (
    _canonical_tokens,
    _chunk_signal_score,
    _realign_event_times,
    generate_insights,
)
from earnings_call_analyst_agent.research import build_research_pack, fetch_market_news
from earnings_call_analyst_agent.youtube_ingest import (
    chunk_transcript,
    extract_video_id,
    load_transcript,
    parse_transcribed_segments,
)


@pytest.mark.parametrize(
    ("url", "video_id"),
    [
        ("https://www.youtube.com/watch?v=abcDEF12345", "abcDEF12345"),
        ("https://youtu.be/abcDEF12345?t=120", "abcDEF12345"),
        ("https://www.youtube.com/live/abcDEF12345?si=x", "abcDEF12345"),
        ("abcDEF12345", "abcDEF12345"),
    ],
)
def test_extract_video_id_handles_common_youtube_urls(url, video_id):
    assert extract_video_id(url) == video_id


def test_extract_video_id_rejects_invalid_values():
    with pytest.raises(ValueError):
        extract_video_id("https://example.com/not-youtube")


def test_chunk_transcript_combines_segments_until_window_limit():
    segments = [
        TranscriptSegment(start=0, duration=3, text="Good afternoon everyone."),
        TranscriptSegment(start=3, duration=3, text="Revenue grew twelve percent."),
        TranscriptSegment(start=9, duration=3, text="Margins expanded by 80 basis points."),
    ]

    chunks = chunk_transcript(segments, window_seconds=7)

    assert len(chunks) == 2
    assert chunks[0].start == 0
    assert chunks[0].end == 6
    assert "Revenue grew" in chunks[0].text
    assert chunks[1].start == 9
    assert chunks[1].end == 12


def test_insight_event_reveal_order_uses_start_time_then_severity():
    events = [
        InsightEvent(
            id="later",
            start_time=20,
            end_time=25,
            agent="cfo_tone",
            severity="low",
            headline="Later",
            quote="Later quote",
            confidence=0.6,
        ),
        InsightEvent(
            id="high",
            start_time=10,
            end_time=13,
            agent="surprise_detector",
            severity="high",
            headline="High",
            quote="High quote",
            confidence=0.9,
        ),
        InsightEvent(
            id="medium",
            start_time=10,
            end_time=14,
            agent="numbers_reconciler",
            severity="medium",
            headline="Medium",
            quote="Medium quote",
            confidence=0.8,
        ),
    ]

    assert [event.id for event in sorted(events)] == ["high", "medium", "later"]


@pytest.mark.parametrize(
    ("quote", "nearby", "actual"),
    [
        (
            "Revenue grew twelve percent",
            "Welcome to the earnings call.",
            "Revenue grew twelve percent in the quarter.",
        ),
        ("Revenue grew 5%", "Revenue grew 50% in Europe.", "Revenue grew 5% overall."),
        ("Revenue grew 5%", "Revenue grew 5.5% last year.", "Revenue grew 5% this year."),
        ("EPS was $1.2", "EPS was $1.25 last year.", "EPS was $1.2 this year."),
        ("Sales hit $5", "Sales hit $5,000 in March.", "Sales hit $5 on launch day."),
        ("Growth was -5%", "Growth was +5% last year.", "Growth was -5% this year."),
        ("5%", "Margins reached 15%.", "Growth was 5%."),
        ("5%", "EPS was $5.", "Growth was 5%."),
    ],
)
def test_realign_event_times_snaps_quote_to_caption_segment(quote, nearby, actual):
    chunks = chunk_transcript(
        [
            TranscriptSegment(start=0, duration=4, text=nearby),
            TranscriptSegment(start=12, duration=5, text=actual),
            TranscriptSegment(start=21, duration=4, text="Operating margin also improved."),
        ],
        window_seconds=60,
    )
    event = InsightEvent(
        id="metric",
        start_time=0,
        end_time=4,
        agent="numbers_reconciler",
        severity="medium",
        headline="Revenue growth called out",
        quote=quote,
        confidence=0.8,
    )

    [realigned] = _realign_event_times([event], chunks)

    assert realigned.start_time == pytest.approx(11.65)
    assert realigned.end_time == 17


def realigned_start(quote, earlier, later, fallback_time=0):
    """Final card time for a quote when two captions compete; the later caption starts at 12s."""
    chunks = chunk_transcript(
        [
            TranscriptSegment(start=0, duration=4, text=earlier),
            TranscriptSegment(start=12, duration=5, text=later),
            TranscriptSegment(start=21, duration=4, text="Operating margin also improved."),
        ],
        window_seconds=60,
    )
    event = InsightEvent(
        id="metric",
        start_time=fallback_time,
        end_time=fallback_time + 4,
        agent="numbers_reconciler",
        severity="medium",
        headline="Figure called out",
        quote=quote,
        confidence=0.8,
    )
    [realigned] = _realign_event_times([event], chunks)
    return realigned.start_time


@pytest.mark.parametrize(
    ("quote", "other_figure", "same_figure"),
    [
        # One figure written several ways.
        ("Revenue rose 5%", "Revenue rose 4%", "Revenue rose 5 %"),
        ("Revenue rose 5%", "Revenue rose 4%", "Revenue rose 5 percent"),
        ("Revenue rose 5%", "Revenue rose 4%", "Revenue rose 5 pct."),
        ("Revenue rose 5%", "Revenue rose 4%", "Revenue rose 5 per cent"),
        ("Revenue rose 5 percent", "Revenue rose 4 percent", "Revenue rose 5%"),
        ("rose 5 percent", "rose 4 percent", "rose 5%"),
        ("Revenue rose +5%", "Revenue rose -5%", "Revenue rose 5%"),
        ("Margin was .5%", "Margin was 5% then", "Margin was 0.5% now"),
        ("Loss was -$10", "Loss was $10 then", "Loss was ($10) now"),
        ("Loss was -$10", "Loss was $10 then", "Loss was $-10 now"),
        ("Change was \u22125%", "Change was 5% then", "Change was -5% now"),
        ("Change was -5%", "Change was 5% then", "Change was \u22125% now"),
        ("Growth was 3-5%", "Growth was -5% then", "Growth was 3\u20135% now"),
        ("Revenue was $5 million", "Revenue was 4 million dollars", "Revenue was 5 million dollars"),
        ("Revenue was 5 million", "Revenue was $4 million", "Revenue was $5 million"),
        # Different figures that share digits.
        ("Margin was 5%", "Margin was .5% then", "Margin was 5% now"),
        ("Growth was -5%", "Growth was 3-5% then", "Growth was -5% now"),
        ("Growth was 5%", "Growth was 3-5% then", "Growth was 5% now"),
        ("Cost was $10", "Cost was \u20ac10 then", "Cost was $10 now"),
        ("Cost was \u20ac10", "Cost was $10 then", "Cost was \u20ac10 now"),
        ("Loss was -$10", "Loss was +$10 then", "Loss was -$10 now"),
        ("Change was \u22125%", "Change was 5% then", "Change was \u22125% now"),
        ("Change was 5%", "Change was \u22125% then", "Change was 5% now"),
        ("Ratio was 1/2", "Ratio was 1:2 then", "Ratio was 1/2 now"),
        ("Ratio was 1:2", "Ratio was 1/2 then", "Ratio was 1:2 now"),
        ("Decline of 5%", "Decline of (5%) then", "Decline of 5% now"),
        ("Decline of (5%)", "Decline of 5% then", "Decline of (5%) now"),
        ("Price was $10", "Price was $100 then", "Price was $10 now"),
        ("Rate was 10%", "Rate was 100% then", "Rate was 10% now"),
        ("EPS of 1.5", "EPS of 1.50 then", "EPS of 1.5 now"),
        ("Sales of 1.5", "Sales of 1.5B then", "Sales of 1.5 now"),
        ("Sales of 1.5", "Sales of 15 then", "Sales of 1.5 now"),
        ("In 2024 we grew", "In 20245 we grew", "In 2024 we grew"),
        # A figure on its own, with no words to score.
        ("5%", "It fell (5%).", "Growth was 5%."),
        ("5%", "Up .5% only.", "Growth was 5%."),
        ("-5%", "Guide is 3-5%.", "Growth was -5%."),
        ("$10", "It was \u20ac10.", "It was $10."),
        ("1/2", "Odds of 1:2.", "About 1/2 left."),
        # Hyphens and parentheses that are not signs.
        ("filed our 10-K", "filed our 10-Q then", "filed our 10-K now"),
        ("since COVID-19 began", "since COVID began", "since COVID-19 began"),
        ("grew 8% (10% in constant currency)", "grew 8% then", "grew 8% (10% in constant currency) now"),
    ],
)
def test_realign_event_times_picks_the_caption_with_the_quoted_figure(quote, other_figure, same_figure):
    assert realigned_start(quote, other_figure, same_figure) == pytest.approx(11.65)
    # The same caption wins when the model's own timestamp points at the other one.
    assert realigned_start(quote, same_figure, other_figure, fallback_time=12) == 0


def test_realign_event_times_falls_back_to_model_time_when_no_caption_has_the_figure():
    assert realigned_start("5%", "Margins reached 15%.", "EPS was $5.", fallback_time=13) == pytest.approx(11.65)
    assert realigned_start("5%", "Margins reached 15%.", "EPS was $5.", fallback_time=1) == 0


@pytest.mark.parametrize(
    ("text", "tokens"),
    [
        ("Revenue rose 5 %, then 5 percent, 5 pct. and 5-percent", ["revenue", "rose", "5%", "then", "5%", "5%", "and", "5%"]),
        ("5 percentage points", ["5", "percentage", "points"]),
        (".5% 0.5% -.5% $.50", ["0.5%", "0.5%", "-0.5%", "$0.50"]),
        ("-5% \u22125% \u20135% (5%) ( 5 % ) (-5%)", ["-5%"] * 6),
        ("+5% +$10", ["5%", "$10"]),
        ("-$10 $-10 ($10) \u2212$10 \u00a3-3", ["-$10", "-$10", "-$10", "-$10", "-\u00a33"]),
        ("3-5% 3\u20135% 10%-12% $10-$12", ["3~5%", "3~5%", "10%~12%", "$10~$12"]),
        ("3 - 5%, 3 -5%", ["3", "5%", "3", "-5%"]),
        ("1/2 1:2 12/31/2024 10:30am", ["1/2", "1:2", "12/31/2024", "10:30am"]),
        ("10-K, COVID-19, Q3-2024, 5-year, non-GAAP", ["10", "k", "covid", "19", "q3", "2024", "5", "year", "non", "gaap"]),
        ("margin\u20145% better, up--5%", ["margin", "5%", "better", "up", "5%"]),
        ("grew 8% (10% in constant currency)", ["grew", "8%", "10%", "in", "constant", "currency"]),
        ("$5,000 1,200.50 1.5B 1.50 10x", ["$5,000", "1,200.50", "1.5b", "1.50", "10x"]),
        ("EPS was $5. It grew 5%.", ["eps", "was", "$5", "it", "grew", "5%"]),
        ("", []),
        ("\u2014 % $ ( ) -", []),
    ],
)
def test_figures_are_tokenized_whole_and_spelled_one_way(text, tokens):
    assert _canonical_tokens(text) == tokens


def test_realign_event_times_prefers_where_quote_begins_for_spanning_quotes():
    chunks = chunk_transcript(
        [
            TranscriptSegment(start=18, duration=4, text="We're no strangers to love."),
            TranscriptSegment(start=22, duration=4, text="You know the rules and so do I."),
        ],
        window_seconds=60,
    )
    event = InsightEvent(
        id="context",
        start_time=22,
        end_time=26,
        agent="market_narrator",
        severity="low",
        headline="Not an earnings call",
        quote="We're no strangers to love You know the rules and so do I",
        confidence=0.8,
    )

    [realigned] = _realign_event_times([event], chunks)

    assert realigned.start_time == pytest.approx(17.65)


def test_research_pack_handles_null_ticker_from_identity(monkeypatch):
    monkeypatch.setattr(
        "earnings_call_analyst_agent.research.infer_company_identity",
        lambda *_: {
            "company": "Example Co",
            "ticker": None,
            "fiscal_period": None,
            "peers": None,
            "confidence": 0.2,
        },
    )

    pack = build_research_pack(
        metadata=type(
            "Metadata",
            (),
            {"title": "Example Q4 earnings call", "author_name": "Example IR"},
        )(),
        transcript=[TranscriptSegment(start=0, duration=1, text="Welcome to the call.")],
    )

    assert pack.company == "Example Co"
    assert pack.ticker == ""
    assert pack.peers == []


def test_load_transcript_falls_back_to_audio_transcription(monkeypatch):
    def captions_fail(_video_id):
        raise RuntimeError("Subtitles are disabled for this video")

    monkeypatch.setattr("earnings_call_analyst_agent.youtube_ingest.fetch_transcript", captions_fail)
    monkeypatch.setattr(
        "earnings_call_analyst_agent.youtube_ingest.transcribe_audio_with_adk",
        lambda video_id: [TranscriptSegment(start=0, duration=5, text="Fallback transcript")],
    )

    segments, source = load_transcript("abcDEF12345")

    assert source == "adk_audio"
    assert segments[0].text == "Fallback transcript"


def test_fetch_market_news_prefers_adk_grounded_search(monkeypatch):
    grounded = [
        ResearchDocument(
            title="Tesla shares rise after delivery update - Reuters",
            kind="news",
            url="https://www.reuters.com/example",
        )
    ]
    monkeypatch.setattr("earnings_call_analyst_agent.research.fetch_adk_grounded_news", lambda *_args, **_kwargs: grounded)

    assert fetch_market_news("TSLA", "Tesla") == grounded


def test_fetch_market_news_does_not_use_non_adk_fallbacks(monkeypatch):
    monkeypatch.setattr("earnings_call_analyst_agent.research.fetch_adk_grounded_news", lambda *_args, **_kwargs: [])

    assert fetch_market_news("TSLA", "Tesla") == []


def test_generate_insights_does_not_emit_local_heuristic_cards_without_adk(monkeypatch):
    monkeypatch.setattr("earnings_call_analyst_agent.agent.has_adk_credentials", lambda: False)
    chunks = chunk_transcript(
        [TranscriptSegment(start=0, duration=5, text="Revenue grew 12 percent and margin expanded.")],
        window_seconds=60,
    )

    insights = generate_insights(
        VideoMetadata(video_id="abcDEF12345", title="Example Q4 earnings call"),
        ResearchPack(company="Example Co", ticker="EXM"),
        chunks,
    )

    assert insights == []


def test_generate_insights_uses_adk_agent_path(monkeypatch):
    monkeypatch.setattr("earnings_call_analyst_agent.agent.has_adk_credentials", lambda: True)
    monkeypatch.setattr("earnings_call_analyst_agent.agent.root_agent", object())
    monkeypatch.setattr(
        "earnings_call_analyst_agent.agent.run_adk_agent_text",
        lambda *_args, **_kwargs: """
        {"insights": [{
          "start_time": 0,
          "end_time": 5,
          "agent": "numbers_reconciler",
          "severity": "medium",
          "headline": "Revenue growth called out",
          "quote": "Revenue grew 12 percent",
          "confidence": 0.82,
          "explanation": "Revenue acceleration matters for investor expectations.",
          "mini_viz": {"type": "metric_table", "title": "Revenue", "rows": [["Current", "12%"]]},
          "citations": [{"label": "Transcript segment", "source": "YouTube captions"}]
        }]}
        """,
    )
    chunks = chunk_transcript(
        [TranscriptSegment(start=0, duration=5, text="Revenue grew 12 percent and margin expanded.")],
        window_seconds=60,
    )

    insights = generate_insights(
        VideoMetadata(video_id="abcDEF12345", title="Example Q4 earnings call"),
        ResearchPack(company="Example Co", ticker="EXM"),
        chunks,
    )

    assert [insight.headline for insight in insights] == ["Revenue growth called out"]


def test_gemini_key_is_aliased_for_adk(monkeypatch):
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")

    _ensure_google_api_key_alias()

    assert __import__("os").environ["GOOGLE_API_KEY"] == "test-key"


def test_vertex_ai_env_counts_as_adk_credentials(monkeypatch):
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("GOOGLE_GENAI_USE_VERTEXAI", "True")
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "demo-project")

    assert has_adk_credentials() is True
    assert adk_auth_mode() == "vertex_ai"


def test_missing_vertex_project_does_not_count_as_adk_credentials(monkeypatch):
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_CLOUD_PROJECT", raising=False)
    monkeypatch.setenv("GOOGLE_GENAI_USE_VERTEXAI", "True")

    assert has_adk_credentials() is False
    assert adk_auth_mode() == "missing"


def test_parse_transcribed_segments_accepts_json_with_code_fences():
    text = """
    ```json
    {"segments": [
      {"start": 0, "duration": 4.5, "text": "Welcome to the call."},
      {"start": 4.5, "end": 9, "text": "Revenue grew this quarter."}
    ]}
    ```
    """

    segments = parse_transcribed_segments(text)

    assert [segment.text for segment in segments] == [
        "Welcome to the call.",
        "Revenue grew this quarter.",
    ]
    assert segments[1].duration == 4.5


def test_shared_json_parser_accepts_fenced_json():
    assert parse_json_object('```json\n{"ok": true}\n```') == {"ok": True}


def test_invalid_transcript_segments_do_not_discard_valid_neighbors():
    import json

    segments = parse_transcribed_segments(json.dumps({"segments": [
        {"start": 0, "duration": 1, "text": "First"},
        {"start": -1, "duration": 2, "text": "Negative start"},
        {"start": "NaN", "duration": 1, "text": "Non-finite start"},
        {"start": 1, "duration": "Infinity", "text": "Non-finite duration"},
        {"start": 1, "duration": -1, "text": "Negative duration"},
        {"start": 2, "duration": 1, "text": None},
        {"start": 3, "duration": 1, "text": "Last"},
    ]}))
    assert [segment.text for segment in segments] == ["First", "Last"]


def test_signal_score_ignores_short_terms_inside_other_words():
    # "said", "remain", "maintain" contain "ai"; "steps" and "keeps" contain "eps".
    boilerplate = "As I said, we remain focused and maintain our steps. It keeps going."

    assert _chunk_signal_score(boilerplate) == 0


def test_signal_score_counts_short_terms_as_whole_words():
    assert _chunk_signal_score("AI demand lifted EPS. AI-driven margins.") == 5
    # Company names and plurals still count.
    assert _chunk_signal_score("OpenAI partnership") == 1
    assert _chunk_signal_score("xAI and OpenAI") == 2
    assert _chunk_signal_score("AIs") == 1
