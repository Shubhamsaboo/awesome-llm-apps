import importlib.util
import os
import re
import sys
import unittest
from contextlib import nullcontext
from pathlib import Path
from types import ModuleType
from unittest.mock import patch

import agno.agent
import agno.models.google

APP_DIR = Path(__file__).resolve().parent
DEFAULT_MODEL = "gemini-3.5-flash-lite"


class _Sidebar:
    @staticmethod
    def text_input(*args, **kwargs):
        return "dummy-google-key"


def _fake_streamlit(errors):
    streamlit = ModuleType("streamlit")
    streamlit.sidebar = _Sidebar()
    streamlit.button = lambda *args, **kwargs: True
    streamlit.text_input = lambda *args, **kwargs: "dummy topic"
    streamlit.spinner = lambda *args, **kwargs: nullcontext()
    streamlit.error = lambda message: errors.append(message)

    def no_op(*args, **kwargs):
        return None

    for name in (
        "caption",
        "info",
        "subheader",
        "title",
        "warning",
        "write",
    ):
        setattr(streamlit, name, no_op)
    return streamlit


class DefaultModelTest(unittest.TestCase):
    def load_model_ids(self, model_override=None):
        model_ids = []
        errors = []

        class CapturingGemini:
            def __init__(self, *, id, api_key):
                self.id = id
                self.api_key = api_key
                model_ids.append(id)

        class OfflineAgent:
            def __init__(self, *args, **kwargs):
                pass

            def run(self, *args, **kwargs):
                raise RuntimeError("offline test stopped agent execution")

        environment = {} if model_override is None else {"GEMINI_MODEL": model_override}
        with patch.dict(os.environ, environment, clear=False):
            if model_override is None:
                os.environ.pop("GEMINI_MODEL", None)
            spec = importlib.util.spec_from_file_location(
                "test_default_model_app", APP_DIR / "startup_trends_agent.py"
            )
            self.assertIsNotNone(spec)
            self.assertIsNotNone(spec.loader)
            module = importlib.util.module_from_spec(spec)
            with (
                patch.dict(sys.modules, {"streamlit": _fake_streamlit(errors)}),
                patch.object(agno.models.google, "Gemini", CapturingGemini),
                patch.object(agno.agent, "Agent", OfflineAgent),
            ):
                spec.loader.exec_module(module)

        self.assertEqual(
            errors, ["An error occurred: offline test stopped agent execution"]
        )
        return model_ids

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
