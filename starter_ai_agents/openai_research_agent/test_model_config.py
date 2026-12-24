import os
import unittest
from pathlib import Path
from unittest.mock import patch

import agents
from streamlit.testing.v1 import AppTest


APP = Path(__file__).with_name("research_agent.py")


class ResearchModelConfigTest(unittest.TestCase):
    def assert_app_uses_model(self, configured, expected):
        with patch.dict(os.environ, {"OPENAI_API_KEY": "offline-test-key"}):
            if configured is None:
                os.environ.pop("OPENAI_MODEL", None)
            else:
                os.environ["OPENAI_MODEL"] = configured

            with (
                patch("dotenv.load_dotenv"),
                patch("agents.Agent", wraps=agents.Agent) as create_agent,
                patch.object(agents.Runner, "run") as run,
            ):
                app = AppTest.from_file(str(APP)).run()
                self.assertFalse(app.exception)
                self.assertEqual(
                    {call.kwargs["name"]: call.kwargs["model"]
                     for call in create_agent.call_args_list},
                    {
                        "Research Agent": expected,
                        "Editor Agent": expected,
                        "Triage Agent": expected,
                    },
                )
                run.assert_not_called()

    def test_all_agents_use_the_default_when_unset_or_blank(self):
        for configured in (None, "", "  "):
            with self.subTest(configured=configured):
                self.assert_app_uses_model(configured, "gpt-6-luna")

    def test_all_agents_use_the_custom_model(self):
        self.assert_app_uses_model("  example-model  ", "example-model")


if __name__ == "__main__":
    unittest.main()
