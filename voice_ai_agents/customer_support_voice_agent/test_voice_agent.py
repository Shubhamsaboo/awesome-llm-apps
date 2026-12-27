import asyncio
import base64
import io
import os
import sys
import unittest
import wave
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import MagicMock, patch


def _module(name, **attributes):
    result = ModuleType(name)
    result.__dict__.update(attributes)
    return result


class _FakeAgent:
    def __init__(self, **kwargs):
        self.kwargs = kwargs
        self.model = kwargs.get("model")


models = _module(
    "qdrant_client.http.models",
    PointStruct=SimpleNamespace,
    Distance=SimpleNamespace(COSINE="cosine"),
    VectorParams=MagicMock(),
)
dependencies = {
    "firecrawl": _module("firecrawl", FirecrawlApp=MagicMock()),
    "qdrant_client": _module("qdrant_client", QdrantClient=MagicMock()),
    "qdrant_client.http": _module("qdrant_client.http", models=models),
    "qdrant_client.http.models": models,
    "fastembed": _module("fastembed", TextEmbedding=MagicMock()),
    "agents": _module("agents", Agent=_FakeAgent, Runner=MagicMock(),
                      OpenAIProvider=MagicMock(), RunConfig=MagicMock()),
    "openai": _module("openai", AsyncOpenAI=MagicMock()),
    "streamlit": MagicMock(),
    "dotenv": _module("dotenv", load_dotenv=lambda: None),
}
with patch.dict(sys.modules, dependencies):
    import customer_support_voice_agent as app


class _FakeRealtimeConnection:
    def __init__(self, event_batches):
        self._batches = list(event_batches)
        self.created_responses = []

        class _ResponseNamespace:
            def __init__(self, outer):
                self._outer = outer

            async def create(self, *, response):
                self._outer.created_responses.append(response)

        self.response = _ResponseNamespace(self)

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    def __aiter__(self):
        batch = self._batches.pop(0) if self._batches else []
        self._iter = iter(batch)
        return self

    async def __anext__(self):
        try:
            return next(self._iter)
        except StopIteration:
            raise StopAsyncIteration


class _FakeRealtimeClient:
    def __init__(self, connection):
        self.connection = connection
        self.connected_models = []

        class _RealtimeNamespace:
            def __init__(self, outer):
                self._outer = outer

            def connect(self, *, model):
                self._outer.connected_models.append(model)
                return self._outer.connection

        self.realtime = _RealtimeNamespace(self)


class VoiceAgentModelTests(unittest.TestCase):
    def test_no_retired_gpt4o_models_in_source(self):
        source = Path(app.__file__).read_text(encoding="utf-8")
        self.assertNotIn("gpt-4o", source)
        self.assertNotIn("tts-1", source)

    def test_default_and_env_override_models(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(app.get_openai_model_id(), "gpt-6-luna")
            self.assertEqual(app.get_tts_model_id(), "gpt-realtime-2.1-mini")
            processor, tts = app.setup_agents()
            self.assertEqual(processor.model, "gpt-6-luna")
            self.assertEqual(tts.model, "gpt-6-luna")
            # Sessions share os.environ, so building agents must not put a key there.
            self.assertNotIn("OPENAI_API_KEY", os.environ)

        with patch.dict(
            os.environ,
            {
                "OPENAI_MODEL": " gpt-6.2-sol ",
                "OPENAI_TTS_MODEL": " gpt-realtime-2.1 ",
            },
            clear=True,
        ):
            self.assertEqual(app.get_openai_model_id(), "gpt-6.2-sol")
            self.assertEqual(app.get_tts_model_id(), "gpt-realtime-2.1")
            processor, tts = app.setup_agents()
            self.assertEqual(processor.model, "gpt-6.2-sol")
            self.assertEqual(tts.model, "gpt-6.2-sol")

    def test_synthesize_speech_realtime_produces_valid_wav(self):
        pcm_chunk = b"\x01\x02" * 100
        events = [
            SimpleNamespace(
                type="response.output_audio.delta",
                delta=base64.b64encode(pcm_chunk).decode("ascii"),
            ),
            SimpleNamespace(
                type="response.done",
                response=SimpleNamespace(status="completed"),
            ),
        ]
        connection = _FakeRealtimeConnection([events])
        client = _FakeRealtimeClient(connection)

        with patch.dict(os.environ, {}, clear=True):
            wav_bytes = asyncio.run(
                app.synthesize_speech_realtime(
                    client,
                    text="Welcome to support.",
                    voice="coral",
                    instructions="Speak warmly.",
                )
            )

        self.assertEqual(client.connected_models, ["gpt-realtime-2.1-mini"])
        self.assertEqual(len(connection.created_responses), 1)
        req = connection.created_responses[0]
        self.assertEqual(req["conversation"], "none")
        self.assertEqual(req["audio"]["output"]["voice"], "coral")
        with wave.open(io.BytesIO(wav_bytes), "rb") as wav_file:
            self.assertEqual(wav_file.getnchannels(), 1)
            self.assertEqual(wav_file.getsampwidth(), 2)
            self.assertEqual(wav_file.getframerate(), app.REALTIME_SAMPLE_RATE)
            self.assertEqual(wav_file.readframes(100), pcm_chunk)

    def test_synthesize_speech_realtime_raises_on_api_error(self):
        events = [
            SimpleNamespace(
                type="error",
                error=SimpleNamespace(message="rate limit exceeded"),
            )
        ]
        connection = _FakeRealtimeConnection([events])
        client = _FakeRealtimeClient(connection)

        with self.assertRaisesRegex(RuntimeError, "rate limit exceeded"):
            asyncio.run(
                app.synthesize_speech_realtime(client, text="Hello", voice="coral")
            )


if __name__ == "__main__":
    unittest.main()
