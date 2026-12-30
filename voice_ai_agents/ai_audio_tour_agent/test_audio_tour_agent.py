"""Offline tests for the Gemini-powered AI Audio Tour Agent."""

from __future__ import annotations

import asyncio
import io
import os
import sys
import unittest
import wave
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from streamlit.testing.v1 import AppTest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import tour_agent

APP_PATH = Path(__file__).with_name("ai_audio_tour_agent.py")


def _make_wav(pcm_bytes: bytes, *, rate: int = 24000) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(2)
        writer.setframerate(rate)
        writer.writeframes(pcm_bytes)
    return buf.getvalue()


def _make_audio_response(data: bytes, mime_type: str = "audio/wav"):
    part = SimpleNamespace(inline_data=SimpleNamespace(data=data, mime_type=mime_type))
    return SimpleNamespace(parts=[part], candidates=[SimpleNamespace(content=SimpleNamespace(parts=[part]))])


class ModelConfigTests(unittest.TestCase):
    def test_defaults_and_blank_env_values(self):
        with patch.dict(
            os.environ,
            {"GEMINI_MODEL": "  ", "GEMINI_TTS_MODEL": "", "GEMINI_TTS_VOICE": "\t"},
            clear=True,
        ):
            self.assertEqual(tour_agent.get_text_model(), "gemini-helium")
            self.assertEqual(tour_agent.get_tts_model(), "gemini-3.8-flash-tts")
            self.assertEqual(tour_agent.get_tts_voice(), "Kore")

    def test_env_overrides_are_trimmed(self):
        with patch.dict(
            os.environ,
            {
                "GEMINI_MODEL": " gemini-3.8-flash ",
                "GEMINI_TTS_MODEL": " gemini-3.8-flash-lite-tts ",
                "GEMINI_TTS_VOICE": " Aoede ",
            },
            clear=True,
        ):
            self.assertEqual(tour_agent.get_text_model(), "gemini-3.8-flash")
            self.assertEqual(tour_agent.get_tts_model(), "gemini-3.8-flash-lite-tts")
            self.assertEqual(tour_agent.get_tts_voice(), "Aoede")


class ParallelResearchTests(unittest.IsolatedAsyncioTestCase):
    async def test_selected_topics_run_in_parallel_with_google_search_grounding(self):
        started: set[str] = set()
        both_started = asyncio.Event()
        calls: list[dict] = []

        async def fake_generate_content(*, model, contents, config=None):
            calls.append({"model": model, "contents": contents, "config": config})
            if config is not None:
                topic = "Architecture" if "architecture" in contents else "History"
                started.add(topic)
                if len(started) == 2:
                    both_started.set()
                await both_started.wait()
                return SimpleNamespace(text=f"{topic} notes for Rome.")
            return SimpleNamespace(text="Welcome to Rome. Here is your assembled tour.")

        fake_client = MagicMock()
        fake_aio = MagicMock()
        fake_aio.__aenter__ = AsyncMock(return_value=fake_aio)
        fake_aio.__aexit__ = AsyncMock(return_value=None)
        fake_aio.models.generate_content = AsyncMock(side_effect=fake_generate_content)
        fake_client.aio = fake_aio

        with (
            patch.dict(os.environ, {}, clear=True),
            patch.object(tour_agent, "_create_client", return_value=fake_client) as create_client,
        ):
            script = await asyncio.wait_for(
                tour_agent.generate_tour_script(
                    location="Rome",
                    interests=["History", "Architecture"],
                    duration_minutes=10,
                    api_key="test-gemini-key",
                    voice_style="Enthusiastic & Energetic",
                ),
                timeout=2,
            )

        self.assertEqual(script, "Welcome to Rome. Here is your assembled tour.")
        create_client.assert_called_once_with("test-gemini-key")
        fake_aio.__aexit__.assert_awaited_once()
        self.assertEqual(len(calls), 3)

        research_calls = [c for c in calls if c["config"] is not None]
        self.assertEqual(len(research_calls), 2)
        for call in research_calls:
            self.assertEqual(call["model"], "gemini-helium")
            self.assertTrue(any(t.google_search is not None for t in call["config"].tools))

        assembly_call = next(c for c in calls if c["config"] is None)
        self.assertEqual(assembly_call["model"], "gemini-helium")
        self.assertIn("Enthusiastic & Energetic", assembly_call["contents"])
        self.assertIn("[Architecture]", assembly_call["contents"])
        self.assertIn("[History]", assembly_call["contents"])
        self.assertNotIn("[Culinary]", assembly_call["contents"])

    async def test_failed_topic_cancels_sibling_tasks(self):
        started, cancelled = asyncio.Event(), asyncio.Event()

        async def fake_generate_content(*, model, contents, config=None):
            if "architecture" in contents:
                await started.wait()
                raise RuntimeError("search failed")
            started.set()
            try:
                await asyncio.Future()
            finally:
                cancelled.set()

        fake_client = MagicMock()
        fake_aio = MagicMock()
        fake_aio.__aenter__ = AsyncMock(return_value=fake_aio)
        fake_aio.__aexit__ = AsyncMock(return_value=None)
        fake_aio.models.generate_content = AsyncMock(side_effect=fake_generate_content)
        fake_client.aio = fake_aio

        with patch.object(tour_agent, "_create_client", return_value=fake_client):
            with self.assertRaisesRegex(RuntimeError, "search failed"):
                await asyncio.wait_for(
                    tour_agent.generate_tour_script(
                        location="Rome",
                        interests=["Architecture", "History"],
                        duration_minutes=5,
                        api_key="test-gemini-key",
                    ),
                    timeout=2,
                )

        self.assertTrue(cancelled.is_set())
        fake_aio.__aexit__.assert_awaited_once()


class SpeechSynthesisTests(unittest.TestCase):
    def test_split_for_tts_respects_budget(self):
        long_text = " ".join(f"Sentence {i} describes a historic plaza." for i in range(120))
        chunks = tour_agent.split_for_tts(long_text, max_chars=400)
        self.assertGreater(len(chunks), 2)
        self.assertTrue(all(len(c) <= 400 for c in chunks))

    def test_synthesize_speech_combines_wav_and_pcm_chunks_on_v1beta(self):
        chunk_one = _make_wav(b"\x01\x00" * 100, rate=24000)
        chunk_two_pcm = b"\x02\x00" * 100
        responses = [
            _make_audio_response(chunk_one, "audio/wav"),
            _make_audio_response(chunk_two_pcm, "audio/L16;codec=pcm;rate=24000"),
        ]

        fake_client = MagicMock()
        fake_client.__enter__.return_value = fake_client
        fake_client.models.generate_content.side_effect = responses

        long_script = ("First paragraph about Kyoto.\n\n" * 60) + ("Second paragraph.\n\n" * 60)
        with (
            patch.dict(os.environ, {}, clear=True),
            patch.object(tour_agent, "_create_client", return_value=fake_client) as create_client,
            patch.object(tour_agent, "MAX_TTS_CHARS", 1200),
        ):
            wav_bytes = tour_agent.synthesize_speech(
                script=long_script,
                api_key="tts-key",
                voice_style="Professional & Detailed",
                voice_name="Aoede",
            )

        create_client.assert_called_once_with("tts-key", api_version="v1beta")
        fake_client.__exit__.assert_called_once()
        self.assertEqual(fake_client.models.generate_content.call_count, 2)

        first_call = fake_client.models.generate_content.call_args_list[0].kwargs
        self.assertEqual(first_call["model"], "gemini-3.8-flash-tts")
        self.assertEqual(first_call["config"].response_modalities, ["AUDIO"])
        self.assertEqual(
            first_call["config"].speech_config.voice_config.prebuilt_voice_config.voice_name,
            "Aoede",
        )
        self.assertIn("museum or city guide", first_call["contents"])

        with wave.open(io.BytesIO(wav_bytes), "rb") as reader:
            self.assertEqual((reader.getnchannels(), reader.getsampwidth(), reader.getframerate()), (1, 2, 24000))
            self.assertEqual(reader.readframes(reader.getnframes()), (b"\x01\x00" * 100) + (b"\x02\x00" * 100))

    def test_synthesize_speech_raises_when_audio_missing(self):
        fake_client = MagicMock()
        fake_client.__enter__.return_value = fake_client
        fake_client.models.generate_content.return_value = SimpleNamespace(parts=[], candidates=[])
        with patch.object(tour_agent, "_create_client", return_value=fake_client):
            with self.assertRaisesRegex(RuntimeError, "did not return audio"):
                tour_agent.synthesize_speech("Hello world", api_key="tts-key")
        fake_client.__exit__.assert_called_once()


class StreamlitSessionTests(unittest.TestCase):
    def test_empty_research_or_script_shows_the_original_error(self):
        for replies, message in [
            ([""], "Gemini returned empty history research for Rome."),
            (["History notes", " "], "Gemini returned an empty tour script for Rome."),
        ]:
            with (
                self.subTest(message=message),
                patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}, clear=True),
                patch.object(tour_agent, "_create_client") as client,
                patch.object(tour_agent, "synthesize_speech") as speak,
            ):
                models = client.return_value.aio.__aenter__.return_value.models
                models.generate_content = AsyncMock(side_effect=[SimpleNamespace(text=t) for t in replies])
                app = AppTest.from_file(str(APP_PATH)).run()
                next(w for w in app.text_input if w.label == "Location").set_value("Rome")
                app.multiselect[0].set_value(["History"])
                app.button[0].click().run()

                self.assertEqual(list(app.exception), [])
                self.assertIn(message, app.error[0].value)
                speak.assert_not_called()

    def test_tour_survives_reruns_and_keeps_its_original_location(self):
        wav = _make_wav(b"\x00\x00" * 160)
        with (
            patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}, clear=True),
            patch.object(
                tour_agent, "generate_tour_script", side_effect=["Rome walk", "Kyoto walk"]
            ) as generate,
            patch.object(tour_agent, "synthesize_speech", return_value=wav) as speak,
        ):
            app = AppTest.from_file(str(APP_PATH)).run()
            next(w for w in app.text_input if w.label == "Location").set_value("Rome")
            app.button[0].click().run()
            download = app.get("download_button")[0].proto.url

            # Downloading reruns the app without pressing Generate Tour.
            app.run()
            self.assertEqual(len(app.get("audio")), 1)
            self.assertEqual(app.get("download_button")[0].proto.url, download)
            next(w for w in app.text_input if w.label == "Location").set_value("Kyoto").run()
            self.assertIn("Rome", app.expander[0].label)
            self.assertIn("Rome walk", [m.value for m in app.markdown])
            self.assertEqual(app.get("download_button")[0].proto.url, download)
            generate.assert_awaited_once()
            speak.assert_called_once()

            other = AppTest.from_file(str(APP_PATH)).run()
            self.assertFalse(other.exception)
            self.assertFalse(other.get("audio"))
            self.assertFalse(other.get("download_button"))

            app.button[0].click().run()
            self.assertIn("Kyoto walk", [m.value for m in app.markdown])
            self.assertNotIn("Rome walk", [m.value for m in app.markdown])
            self.assertNotEqual(app.get("download_button")[0].proto.url, download)

    def test_failed_narration_keeps_the_new_script_without_old_audio(self):
        wav = _make_wav(b"\x00\x00" * 160)
        with (
            patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}, clear=True),
            patch.object(tour_agent, "generate_tour_script", side_effect=["First walk", "New walk"]),
            patch.object(
                tour_agent, "synthesize_speech", side_effect=[wav, RuntimeError("Narration failed")]
            ) as speak,
        ):
            app = AppTest.from_file(str(APP_PATH)).run()
            next(w for w in app.text_input if w.label == "Location").set_value("Rome")
            app.button[0].click().run()
            app.button[0].click().run()
            self.assertIn("Narration failed", app.error[0].value)
            self.assertFalse(app.get("audio"))
            app.run()
            self.assertIn("New walk", [m.value for m in app.markdown])
            self.assertFalse(app.get("audio"))
            self.assertFalse(app.get("download_button"))
            self.assertEqual(speak.call_count, 2)

    def test_sidebar_key_overrides_server_env_and_wires_voice_style(self):
        seen_script_calls: list[dict] = []
        seen_tts_calls: list[dict] = []
        sample_wav = _make_wav(b"\x00\x00" * 160)

        async def fake_generate_script(**kwargs):
            seen_script_calls.append(kwargs)
            return f"Tour of {kwargs['location']}"

        def fake_synthesize(**kwargs):
            seen_tts_calls.append(kwargs)
            return sample_wav

        with (
            patch.dict(os.environ, {"GEMINI_API_KEY": "server-key"}, clear=True),
            patch.object(tour_agent, "generate_tour_script", side_effect=fake_generate_script),
            patch.object(tour_agent, "synthesize_speech", side_effect=fake_synthesize),
        ):
            for user, location in [("one", "Rome"), ("two", "Kyoto")]:
                app = AppTest.from_file(str(APP_PATH)).run()
                next(w for w in app.text_input if w.label == "Gemini API Key").set_value(f"key-{user}")
                next(w for w in app.text_input if w.label == "Location").set_value(location)
                next(w for w in app.selectbox if w.label == "Guide Style").set_value("Professional & Detailed")
                app.button[0].click().run()

                self.assertEqual(list(app.exception), [])
                self.assertEqual(len(app.get("audio")), 1)
                self.assertEqual(len(app.get("download_button")), 1)
                self.assertEqual(seen_script_calls[-1]["api_key"], f"key-{user}")
                self.assertEqual(seen_script_calls[-1]["voice_style"], "Professional & Detailed")
                self.assertEqual(seen_tts_calls[-1]["api_key"], f"key-{user}")
                self.assertEqual(seen_tts_calls[-1]["voice_style"], "Professional & Detailed")
            self.assertEqual(os.environ.get("GEMINI_API_KEY"), "server-key")


if __name__ == "__main__":
    unittest.main()
