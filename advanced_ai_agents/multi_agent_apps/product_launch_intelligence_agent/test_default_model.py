import os
import re
import unittest
from pathlib import Path
from unittest.mock import patch

from market_context import market_context

APP_DIR = Path(__file__).resolve().parent
DEFAULT_MODEL = "gemini-3.5-flash-lite"


class DefaultModelTest(unittest.TestCase):
    def load_model_ids(self, model_override=None):
        with (
            patch.dict(os.environ, {}, clear=True),
            patch("market_context.Gemini") as model,
            patch("market_context.Agent") as agent,
        ):
            if model_override is not None:
                os.environ["GEMINI_MODEL"] = model_override
            agent.return_value.run.return_value.content = "Evidence"
            self.assertEqual(market_context("Maps", "key"), "Evidence")
            self.assertEqual(agent.return_value.run.call_count, 3)
            self.assertIn("Evidence", agent.return_value.run.call_args.args[0])
            return [call.kwargs["id"] for call in model.call_args_list]

    def test_default_model(self):
        self.assertEqual(self.load_model_ids(), [DEFAULT_MODEL])

    def test_model_override(self):
        self.assertEqual(
            self.load_model_ids("gemini-test-override"), ["gemini-test-override"]
        )

    def test_empty_model_override_uses_default(self):
        self.assertEqual(self.load_model_ids(""), [DEFAULT_MODEL])

    def test_readme_names_model_configuration_and_not_claude(self):
        readme_path = APP_DIR / "README.md"
        self.assertTrue(readme_path.is_file())
        readme = readme_path.read_text(encoding="utf-8")
        self.assertIn("GEMINI_MODEL", readme)
        self.assertIn(DEFAULT_MODEL, readme)
        self.assertNotIn("Using Claude 3.5 Sonnet", readme)
        self.assertNotIn("Anthropic", readme)

    def test_requirements_include_google_genai(self):
        requirements = (APP_DIR / "requirements.txt").read_text(encoding="utf-8")
        names = [
            re.split(r"[<>=!~\[ ]", line.strip(), maxsplit=1)[0].lower()
            for line in requirements.splitlines()
            if line.strip() and not line.strip().startswith("#")
        ]
        self.assertIn("google-genai", names)


if __name__ == "__main__":
    unittest.main()
