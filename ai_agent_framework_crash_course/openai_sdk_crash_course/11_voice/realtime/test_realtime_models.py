import io
import os
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

from agents.realtime.openai_realtime import OpenAIRealtimeSIPModel

import agent as realtime_agent

REALTIME_DIR = Path(__file__).resolve().parent


async def capture_runner_model_settings():
    captured = {}
    load_dotenv_mock = Mock()

    class EmptySession:
        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc_value, traceback):
            return None

        def __aiter__(self):
            return self

        async def __anext__(self):
            raise StopAsyncIteration

    class CapturingRunner:
        def __init__(self, *, starting_agent, config):
            captured.update(config["model_settings"])

        async def run(self):
            return EmptySession()

    with (
        patch.object(realtime_agent, "load_dotenv", load_dotenv_mock),
        patch.object(realtime_agent, "RealtimeRunner", CapturingRunner),
        redirect_stdout(io.StringIO()),
    ):
        await realtime_agent.main()

    return captured, load_dotenv_mock


class RealtimeModelConfigTests(unittest.IsolatedAsyncioTestCase):
    async def test_realtime_model_default_and_override(self):
        with patch.dict(os.environ, {}, clear=True):
            settings, _ = await capture_runner_model_settings()
            self.assertEqual(settings["model_name"], "gpt-realtime-2.1")

        with patch.dict(os.environ, {"OPENAI_REALTIME_MODEL": "custom-realtime-model"}):
            settings, _ = await capture_runner_model_settings()
            self.assertEqual(settings["model_name"], "custom-realtime-model")

    async def test_sdk_session_payload_uses_current_models(self):
        with patch.dict(os.environ, {}, clear=True):
            settings, _ = await capture_runner_model_settings()
        payload = await OpenAIRealtimeSIPModel.build_initial_session_payload(
            realtime_agent.agent,
            run_config={"model_settings": settings},
        )
        session = payload.model_dump(exclude_none=True)

        self.assertEqual(
            (
                session["model"],
                session["audio"]["input"]["transcription"]["model"],
            ),
            ("gpt-realtime-2.1", "gpt-transcribe"),
        )

    async def test_main_loads_dotenv(self):
        _, load_dotenv_mock = await capture_runner_model_settings()
        load_dotenv_mock.assert_called_once_with()

    def test_billing_handoff_has_description(self):
        self.assertTrue(
            any(
                handoff.agent_name == realtime_agent.billing_agent.name
                and handoff.tool_description == "Transfer to billing support"
                for handoff in realtime_agent.agent.handoffs
            )
        )

    def test_documentation_omits_retired_model_ids(self):
        for filename in ("README.md", "env.example"):
            path = REALTIME_DIR / filename
            self.assertTrue(path.is_file(), f"missing expected file: {path}")
            contents = path.read_text(encoding="utf-8")
            self.assertNotIn("gpt-4o-realtime-preview", contents)
            self.assertNotIn("whisper-1", contents)


if __name__ == "__main__":
    unittest.main()
