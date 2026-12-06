"""Time complete insight generation with deterministic responses and no network."""

import hashlib
import json
from statistics import median
from time import perf_counter

from google.adk.agents import LlmAgent
from google.adk.models.base_llm import BaseLlm
from google.adk.models.llm_response import LlmResponse
from google.genai import types

from earnings_call_analyst_agent import agent
from earnings_call_analyst_agent.schemas import (
    InsightEvent, ResearchPack, TranscriptChunk, TranscriptSegment, VideoMetadata,
)


class FixedResponse(BaseLlm):
    model: str = "offline-alignment-benchmark"
    payload: str

    async def generate_content_async(self, llm_request, stream=False):
        yield LlmResponse(content=types.Content(
            role="model", parts=[types.Part(text=self.payload)]
        ))


def main():
    for count in (16, 32, 64):
        segments = [TranscriptSegment(
            start=i * 6, duration=6,
            text=f"Cohort {i} revenue grew 17 percent while operating margin reached 42 percent.",
        ) for i in range(count * 7)]
        chunks = [TranscriptChunk(
            start=group[0].start, end=group[-1].end,
            text=" ".join(segment.text for segment in group), segments=group,
        ) for group in [segments[i:i+7] for i in range(0, len(segments), 7)]]
        events = [InsightEvent(
            id=f"insight-{i}", start_time=i * 17, end_time=i * 17 + 3,
            agent="numbers_reconciler", severity="medium", headline=f"Cohort {i}",
            quote=segments[(i * 17) % len(segments)].text, confidence=.8,
        ) for i in range(24)]
        payload = json.dumps({"insights": [event.model_dump() for event in events]})
        agent.has_adk_credentials = lambda: True
        agent.root_agent = LlmAgent(
            name="earnings_call_analyst_agent", model=FixedResponse(payload=payload)
        )
        metadata = VideoMetadata(video_id="abcDEF12345", title="Offline fixture")
        research = ResearchPack(company="Example Co")

        def run():
            return [event.model_dump() for event in agent.generate_insights(metadata, research, chunks)]

        expected = run()
        times = []
        for _ in range(5):
            start = perf_counter()
            observed = run()
            times.append(perf_counter() - start)
            assert observed == expected
        digest = hashlib.sha256(json.dumps(expected, sort_keys=True).encode()).hexdigest()
        print(json.dumps({"chunks": count, "segments": len(segments), "events": 24,
                          "seconds": times, "median_seconds": median(times),
                          "output_sha256": digest}))


if __name__ == "__main__":
    main()
