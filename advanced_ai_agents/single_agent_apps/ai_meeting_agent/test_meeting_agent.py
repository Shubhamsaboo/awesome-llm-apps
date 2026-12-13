import os
import unittest
from unittest import mock

from anthropic.resources.messages import Messages
from anthropic.types import Message, TextBlock, Usage
from crewai_tools import SerperDevTool
from streamlit.testing.v1 import AppTest


APP_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "meeting_agent.py")


class MeetingAgentTest(unittest.TestCase):
    def run_app(self, model=None):
        requests = []
        environment = {
            "CREWAI_TRACING_ENABLED": "false",
            "OTEL_SDK_DISABLED": "true",
        }

        def create_message(*args, **kwargs):
            requests.append(kwargs.copy())
            return Message(
                id="msg_1",
                type="message",
                role="assistant",
                model=kwargs["model"],
                content=[TextBlock(type="text", text="Final Answer: MOCK BRIEFING")],
                stop_reason="end_turn",
                stop_sequence=None,
                usage=Usage(input_tokens=1, output_tokens=1),
            )

        # Each run owns its model selection and restores the process environment.
        with mock.patch.dict(os.environ, environment):
            os.environ.pop("ANTHROPIC_MODEL", None)
            if model is not None:
                os.environ["ANTHROPIC_MODEL"] = model

            with (
                mock.patch.object(
                    Messages,
                    "create",
                    autospec=False,
                    side_effect=create_message,
                ),
                mock.patch.object(
                    SerperDevTool,
                    "_run",
                    autospec=False,
                    return_value="Mock search results",
                ),
            ):
                at = AppTest.from_file(APP_PATH, default_timeout=120)
                at.run()
                at.sidebar.text_input[0].input("dummy-anthropic-key")
                at.sidebar.text_input[1].input("dummy-serper-key")
                at.run()
                at.main.text_input[0].input("Example Corp")
                at.main.text_input[1].input("Plan the quarterly review")
                at.main.text_area[0].input("Alex, CEO")
                at.main.text_input[2].input("Growth")
                at.button[0].click().run()

        self.assertFalse(at.exception)
        return at, requests

    def test_default_model(self):
        at, requests = self.run_app()

        self.assertTrue(requests)
        self.assertTrue(
            all(request["model"] == "claude-sonnet-5-5" for request in requests)
        )
        self.assertTrue(all("temperature" not in request for request in requests))
        self.assertTrue(any("MOCK BRIEFING" in item.value for item in at.markdown))

    def test_model_override(self):
        _, requests = self.run_app("claude-opus-5-5")

        self.assertTrue(requests)
        self.assertTrue(
            all(request["model"] == "claude-opus-5-5" for request in requests)
        )


if __name__ == "__main__":
    unittest.main()
