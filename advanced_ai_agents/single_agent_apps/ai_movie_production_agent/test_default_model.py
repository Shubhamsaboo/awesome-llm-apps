import os
import re
import unittest
from pathlib import Path
from unittest.mock import patch

from agno.models.google import Gemini
from streamlit.testing.v1 import AppTest


APP_DIR = Path(__file__).resolve().parent
APP_FILE = APP_DIR / "movie_production_agent.py"
DEFAULT_MODEL = "gemini-3.5-flash-lite"


class MovieProductionAgentTest(unittest.TestCase):
    def run_app(self, model_override=None):
        models = []
        original_init = Gemini.__init__

        def capture_model(instance, *args, **kwargs):
            original_init(instance, *args, **kwargs)
            models.append(instance)

        environment = {} if model_override is None else {"GEMINI_MODEL": model_override}
        with patch.dict(os.environ, environment, clear=False):
            if model_override is None:
                os.environ.pop("GEMINI_MODEL", None)
            app = AppTest.from_file(str(APP_FILE))
            app.run()
            app.text_input[0].set_value("dummy-google-key")
            app.text_input[1].set_value("dummy-serp-key")
            with patch.object(Gemini, "__init__", new=capture_model):
                app.run()

        self.assertEqual(list(app.exception), [])
        self.assertEqual(len(models), 3)
        return [model.id for model in models]

    def test_default_model_reaches_all_agents(self):
        self.assertEqual(self.run_app(), [DEFAULT_MODEL] * 3)

    def test_model_override_reaches_all_agents(self):
        override = "gemini-test-override"
        self.assertEqual(self.run_app(override), [override] * 3)

    def test_dependency_and_documentation(self):
        requirements_path = APP_DIR / "requirements.txt"
        readme_path = APP_DIR / "README.md"
        self.assertTrue(requirements_path.is_file())
        self.assertTrue(readme_path.is_file())

        requirements = requirements_path.read_text(encoding="utf-8").splitlines()
        dependency_names = {
            re.split(r"[<>=!~\[]", line.split(";", 1)[0], maxsplit=1)[0].strip().lower()
            for line in requirements
            if line.strip() and not line.lstrip().startswith("#")
        }
        self.assertIn("google-genai", dependency_names)

        readme = readme_path.read_text(encoding="utf-8")
        self.assertNotIn("using Claude 3.5 Sonnet model", readme)
        self.assertNotIn("Anthropic API Key", readme)


if __name__ == "__main__":
    unittest.main()
