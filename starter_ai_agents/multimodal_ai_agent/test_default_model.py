import importlib.util
import os
import sys
import unittest
from pathlib import Path
from types import ModuleType
from unittest.mock import patch

import agno.agent

APP_DIR = Path(__file__).resolve().parent
DEFAULT_MODELS = {
    "multimodal_agent.py": "gemini-3.5-flash-lite",
    "multimodal_reasoning_agent.py": "gemini-3.8-flash",
}


class _Sidebar:
    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return False


def _fake_streamlit():
    streamlit = ModuleType("streamlit")
    streamlit.sidebar = _Sidebar()
    streamlit.cache_resource = lambda function: function
    streamlit.text_input = lambda *args, **kwargs: "dummy-google-key"
    streamlit.file_uploader = lambda *args, **kwargs: None

    def no_op(*args, **kwargs):
        return None

    for name in (
        "caption",
        "header",
        "info",
        "markdown",
        "set_page_config",
        "title",
        "warning",
        "write",
    ):
        setattr(streamlit, name, no_op)
    return streamlit


class DefaultModelTest(unittest.TestCase):
    def load_agents(self, model_override=None):
        agents = []

        class CapturingAgent:
            def __init__(self, *args, model, **kwargs):
                self.model = model
                agents.append(self)

            def run(self, *args, **kwargs):
                raise AssertionError("Agent.run must not be called by this offline test")

        environment = {} if model_override is None else {"GEMINI_MODEL": model_override}
        with patch.dict(os.environ, environment, clear=False):
            if model_override is None:
                os.environ.pop("GEMINI_MODEL", None)
            for index, filename in enumerate(DEFAULT_MODELS):
                module_name = f"test_default_model_app_{index}"
                spec = importlib.util.spec_from_file_location(
                    module_name, APP_DIR / filename
                )
                self.assertIsNotNone(spec)
                self.assertIsNotNone(spec.loader)
                module = importlib.util.module_from_spec(spec)
                with (
                    patch.dict(sys.modules, {"streamlit": _fake_streamlit()}),
                    patch.object(agno.agent, "Agent", CapturingAgent),
                ):
                    spec.loader.exec_module(module)
                    if filename == "multimodal_reasoning_agent.py":
                        module.main()

        self.assertEqual(len(agents), len(DEFAULT_MODELS))
        return [agent.model.id for agent in agents]

    def test_default_models_reach_both_agents(self):
        self.assertEqual(self.load_agents(), list(DEFAULT_MODELS.values()))

    def test_model_override_reaches_both_agents(self):
        override = "gemini-test-override"
        self.assertEqual(self.load_agents(override), [override] * len(DEFAULT_MODELS))

    def test_empty_model_override_uses_defaults(self):
        self.assertEqual(self.load_agents(""), list(DEFAULT_MODELS.values()))

    def test_readme_names_model_configuration(self):
        readme_path = APP_DIR / "README.md"
        self.assertTrue(readme_path.is_file())
        readme = readme_path.read_text(encoding="utf-8")
        self.assertIn("GEMINI_MODEL", readme)
        self.assertIn("gemini-3.5-flash-lite", readme)
        self.assertIn("gemini-3.8-flash", readme)
        self.assertIn("overrides the model of whichever script you run", readme)
        self.assertIn("export GEMINI_MODEL=", readme)


if __name__ == "__main__":
    unittest.main()
