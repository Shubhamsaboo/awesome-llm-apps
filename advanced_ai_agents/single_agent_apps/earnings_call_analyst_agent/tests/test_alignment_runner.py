"""Exercise caption alignment through the real ADK runner without provider I/O."""

import json

from google.adk.agents import LlmAgent
from google.adk.models.base_llm import BaseLlm
from google.adk.models.llm_response import LlmResponse
from google.genai import types

from earnings_call_analyst_agent import agent
from earnings_call_analyst_agent.schemas import (
    ResearchPack,
    TranscriptSegment,
    VideoMetadata,
)
from earnings_call_analyst_agent.youtube_ingest import chunk_transcript


class CaptionResponse(BaseLlm):
    model: str = "offline-caption-response"
    payload: str

    async def generate_content_async(self, llm_request, stream=False):
        yield LlmResponse(
            content=types.Content(
                role="model", parts=[types.Part(text=self.payload)]
            )
        )


def configure_response(monkeypatch, items):
    monkeypatch.setattr(agent, "has_adk_credentials", lambda: True)
    monkeypatch.setattr(
        agent,
        "root_agent",
        LlmAgent(
            name="earnings_call_analyst_agent",
            model=CaptionResponse(payload=json.dumps({"insights": items})),
        ),
    )


def insight(identifier, quote, time):
    return {
        "id": identifier,
        "start_time": time,
        "end_time": time + 1,
        "agent": "numbers_reconciler",
        "severity": "medium",
        "headline": identifier,
        "quote": quote,
        "confidence": 0.8,
    }


def analyze(segments):
    return agent.generate_insights(
        VideoMetadata(video_id="abcDEF12345", title="Example earnings call"),
        ResearchPack(company="Example Co"),
        chunk_transcript(segments, window_seconds=42),
    )


def test_runner_preserves_repeated_quote_and_tokenless_alignment(monkeypatch):
    revenue = "Revenue grew twelve percent in the quarter."
    segments = [
        TranscriptSegment(start=0, duration=3, text="Welcome to the call."),
        TranscriptSegment(start=12, duration=5, text=revenue),
        TranscriptSegment(start=28, duration=0, text="Operating margin expanded."),
        TranscriptSegment(start=72, duration=5, text=revenue),
    ]
    before = [segment.model_dump() for segment in segments]
    configure_response(
        monkeypatch,
        [
            insight("repeated", revenue.upper(), 70),
            insight("short", "?!", 27),
            insight("early", "Welcome to the call", 0),
        ],
    )

    result = analyze(segments)

    assert [(event.id, event.start_time, event.end_time) for event in result] == [
        ("early", 0, 3),
        ("short", 27.65, 28.75),
        ("repeated", 71.65, 77),
    ]
    assert [segment.model_dump() for segment in segments] == before


def test_runner_uses_current_caption_text_on_each_analysis(monkeypatch):
    revenue = "Revenue grew twelve percent in the quarter."
    segments = [
        TranscriptSegment(start=10, duration=4, text=revenue),
        TranscriptSegment(start=50, duration=4, text="Welcome to the call."),
    ]
    configure_response(monkeypatch, [insight("revenue", revenue, 10)])

    [first] = analyze(segments)
    segments[0].text, segments[1].text = segments[1].text, segments[0].text
    [second] = analyze(segments)

    assert (first.start_time, first.end_time) == (9.65, 14)
    assert (second.start_time, second.end_time) == (49.65, 54)
