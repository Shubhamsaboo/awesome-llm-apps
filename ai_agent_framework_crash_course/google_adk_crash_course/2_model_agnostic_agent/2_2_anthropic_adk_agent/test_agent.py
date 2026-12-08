import importlib.util
import os
from pathlib import Path
import sys
import unittest
from unittest import mock
import uuid


# Keep this test process from fetching LiteLLM's remote cost map when run via
# `python -m unittest` from the agent directory.
os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")

AGENT_PATH = Path(__file__).with_name("agent.py")
DEFAULT_MODEL = "openrouter/anthropic/claude-sonnet-5.5"

if not AGENT_PATH.is_file():
    raise FileNotFoundError(f"Agent file does not exist: {AGENT_PATH}")


def load_agent_module():
    """Load a fresh agent module without retaining it in sys.modules."""
    module_name = f"_anthropic_adk_agent_test_{uuid.uuid4().hex}"
    spec = importlib.util.spec_from_file_location(module_name, AGENT_PATH)
    if spec is None or spec.loader is None:
        raise ImportError(f"Could not create an import spec for {AGENT_PATH}")

    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    try:
        spec.loader.exec_module(module)
    finally:
        sys.modules.pop(module_name, None)
    return module


class AgentModelConfigurationTest(unittest.TestCase):
    def test_default_model(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("OPENROUTER_ANTHROPIC_MODEL", None)
            module = load_agent_module()

        self.assertEqual(module.model.model, DEFAULT_MODEL)

    def test_model_override(self):
        override = "anthropic/claude-haiku-5.5"
        with mock.patch.dict(
            os.environ, {"OPENROUTER_ANTHROPIC_MODEL": override}, clear=False
        ):
            module = load_agent_module()

        self.assertEqual(module.model.model, f"openrouter/{override}")

    def test_prefixed_model_override(self):
        override = "openrouter/anthropic/claude-haiku-5.5"
        with mock.patch.dict(
            os.environ, {"OPENROUTER_ANTHROPIC_MODEL": override}, clear=False
        ):
            module = load_agent_module()

        self.assertEqual(module.model.model, override)

    def test_empty_model_falls_back_to_default(self):
        with mock.patch.dict(
            os.environ, {"OPENROUTER_ANTHROPIC_MODEL": ""}, clear=False
        ):
            module = load_agent_module()

        self.assertEqual(module.model.model, DEFAULT_MODEL)

    def test_whitespace_model_falls_back_to_default(self):
        with mock.patch.dict(
            os.environ, {"OPENROUTER_ANTHROPIC_MODEL": " \t\n "}, clear=False
        ):
            module = load_agent_module()

        self.assertEqual(module.model.model, DEFAULT_MODEL)

    def test_legacy_anthropic_model_is_ignored(self):
        with mock.patch.dict(
            os.environ, {"ANTHROPIC_MODEL": "claude-sonnet-5-5"}, clear=False
        ):
            os.environ.pop("OPENROUTER_ANTHROPIC_MODEL", None)
            module = load_agent_module()

        self.assertEqual(module.model.model, DEFAULT_MODEL)


class AgentTurnTest(unittest.IsolatedAsyncioTestCase):
    async def test_real_adk_turn_uses_safe_default_request(self):
        from google.adk.models import lite_llm as adk_lite_llm
        from google.adk.runners import Runner
        from google.adk.sessions import InMemorySessionService
        from google.genai import types
        from litellm import ModelResponse

        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("OPENROUTER_ANTHROPIC_MODEL", None)
            module = load_agent_module()

        getattr(adk_lite_llm, "_ensure_litellm_imported", lambda: None)()
        requests = []

        async def fake_acompletion(**kwargs):
            requests.append(kwargs)
            return ModelResponse(
                model=DEFAULT_MODEL,
                choices=[
                    {
                        "index": 0,
                        "message": {
                            "role": "assistant",
                            "content": "Here is a mocked fun fact.",
                        },
                        "finish_reason": "stop",
                    }
                ],
            )

        session_service = InMemorySessionService()
        await session_service.create_session(
            app_name="anthropic_test",
            user_id="test_user",
            session_id="test_session",
        )
        runner = Runner(
            app_name="anthropic_test",
            agent=module.root_agent,
            session_service=session_service,
        )
        message = types.Content(
            role="user", parts=[types.Part(text="Tell me a fun fact.")]
        )

        with mock.patch.object(
            adk_lite_llm, "acompletion", side_effect=fake_acompletion
        ):
            events = [
                event
                async for event in runner.run_async(
                    user_id="test_user",
                    session_id="test_session",
                    new_message=message,
                )
            ]

        self.assertTrue(events)
        self.assertEqual(len(requests), 1)
        self.assertEqual(requests[0]["model"], DEFAULT_MODEL)
        for sampling_parameter in ("temperature", "top_p", "top_k"):
            self.assertNotIn(sampling_parameter, requests[0])


if __name__ == "__main__":
    unittest.main()
