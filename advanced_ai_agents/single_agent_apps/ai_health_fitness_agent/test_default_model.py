import importlib.util
import os
import sys
import unittest
from pathlib import Path
from types import ModuleType
from unittest.mock import patch

import agno.models.google

APP_DIR = Path(__file__).resolve().parent
DEFAULT_MODEL = "gemini-helium"


class _Context:
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class _SessionState(dict):
    def __getattr__(self, name):
        return self[name]

    def __setattr__(self, name, value):
        self[name] = value


def _fake_streamlit():
    streamlit = ModuleType("streamlit")
    streamlit.session_state = _SessionState()
    streamlit.sidebar = _Context()
    streamlit.sidebar.radio = lambda label, options: options[0]
    streamlit.columns = lambda *args, **kwargs: (_Context(), _Context())
    streamlit.text_input = lambda *args, **kwargs: "dummy-google-key"
    streamlit.number_input = lambda *args, **kwargs: 30
    streamlit.selectbox = lambda *args, **kwargs: "test selection"
    streamlit.button = lambda *args, **kwargs: False

    def no_op(*args, **kwargs):
        return None

    for name in (
        "error",
        "header",
        "markdown",
        "set_page_config",
        "success",
        "title",
        "warning",
    ):
        setattr(streamlit, name, no_op)
    return streamlit


class DefaultModelTest(unittest.TestCase):
    def load_model_ids(self, model_override=None):
        model_ids = []

        class CapturingGemini:
            def __init__(self, *, id, api_key):
                self.id = id
                self.api_key = api_key
                model_ids.append(id)

        environment = {} if model_override is None else {"GEMINI_MODEL": model_override}
        with patch.dict(os.environ, environment, clear=False):
            if model_override is None:
                os.environ.pop("GEMINI_MODEL", None)
            spec = importlib.util.spec_from_file_location(
                "test_default_model_app", APP_DIR / "health_agent.py"
            )
            self.assertIsNotNone(spec)
            self.assertIsNotNone(spec.loader)
            module = importlib.util.module_from_spec(spec)
            with (
                patch.dict(sys.modules, {"streamlit": _fake_streamlit()}),
                patch.object(agno.models.google, "Gemini", CapturingGemini),
            ):
                spec.loader.exec_module(module)
                module.main()

        return model_ids

    def test_default_model(self):
        self.assertEqual(self.load_model_ids(), [DEFAULT_MODEL])

    def test_model_override(self):
        self.assertEqual(
            self.load_model_ids("gemini-test-override"), ["gemini-test-override"]
        )

    def test_empty_model_override_uses_default(self):
        self.assertEqual(self.load_model_ids(""), [DEFAULT_MODEL])

    def test_readme_names_model_configuration(self):
        readme_path = APP_DIR / "README.md"
        self.assertTrue(readme_path.is_file())
        readme = readme_path.read_text(encoding="utf-8")
        self.assertIn("GEMINI_MODEL", readme)
        self.assertIn(DEFAULT_MODEL, readme)


if __name__ == "__main__":
    unittest.main()
