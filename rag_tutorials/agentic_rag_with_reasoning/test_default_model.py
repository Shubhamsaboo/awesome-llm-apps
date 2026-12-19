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
import agno.knowledge.embedder.openai
import agno.knowledge.knowledge
import agno.models.google
import agno.tools.reasoning
import agno.vectordb.lancedb
import dotenv

APP_DIR = Path(__file__).resolve().parent
DEFAULT_MODEL = "gemini-3.5-flash-lite"


class _Context:
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def empty(self):
        return self

    def markdown(self, *args, **kwargs):
        return None


class _SessionState(dict):
    def __getattr__(self, name):
        try:
            return self[name]
        except KeyError as error:
            raise AttributeError(name) from error

    def __setattr__(self, name, value):
        self[name] = value


def _fake_streamlit():
    streamlit = ModuleType("streamlit")
    context = _Context()
    streamlit.sidebar = context
    streamlit.session_state = _SessionState()
    streamlit.cache_resource = lambda *args, **kwargs: lambda function: function
    streamlit.columns = lambda widths: [
        _Context() for _ in range(widths if isinstance(widths, int) else len(widths))
    ]
    streamlit.expander = lambda *args, **kwargs: context
    streamlit.spinner = lambda *args, **kwargs: nullcontext()
    streamlit.container = lambda *args, **kwargs: context
    streamlit.text_input = lambda label, *args, **kwargs: {
        "Google API Key": "dummy-google-key",
        "OpenAI API Key": "dummy-openai-key",
    }.get(label, "")
    streamlit.text_area = lambda *args, **kwargs: "dummy question"
    streamlit.button = lambda *args, **kwargs: False

    def no_op(*args, **kwargs):
        return None

    for name in (
        "divider",
        "error",
        "header",
        "info",
        "markdown",
        "rerun",
        "set_page_config",
        "subheader",
        "success",
        "text",
        "title",
        "write",
    ):
        setattr(streamlit, name, no_op)
        setattr(context, name, no_op)
    return streamlit


class _OfflineKnowledge:
    def __init__(self, *args, **kwargs):
        pass

    def add_content(self, *args, **kwargs):
        return None


class _OfflineObject:
    def __init__(self, *args, **kwargs):
        pass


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
                "test_default_model_app", APP_DIR / "rag_reasoning_agent.py"
            )
            self.assertIsNotNone(spec)
            self.assertIsNotNone(spec.loader)
            module = importlib.util.module_from_spec(spec)
            with (
                patch.dict(sys.modules, {"streamlit": _fake_streamlit()}),
                patch.object(agno.agent, "Agent", _OfflineObject),
                patch.object(
                    agno.knowledge.embedder.openai, "OpenAIEmbedder", _OfflineObject
                ),
                patch.object(agno.knowledge.knowledge, "Knowledge", _OfflineKnowledge),
                patch.object(agno.models.google, "Gemini", CapturingGemini),
                patch.object(agno.tools.reasoning, "ReasoningTools", _OfflineObject),
                patch.object(agno.vectordb.lancedb, "LanceDb", _OfflineObject),
                patch.object(dotenv, "load_dotenv", lambda *args, **kwargs: False),
            ):
                spec.loader.exec_module(module)

        return model_ids

    def test_default_model(self):
        self.assertEqual(self.load_model_ids(), [DEFAULT_MODEL])

    def test_model_override(self):
        self.assertEqual(
            self.load_model_ids("gemini-test-override"), ["gemini-test-override"]
        )

    def test_empty_model_override_uses_default(self):
        self.assertEqual(self.load_model_ids(""), [DEFAULT_MODEL])

    def test_requirements_include_google_genai(self):
        requirements = (APP_DIR / "requirements.txt").read_text(encoding="utf-8")
        names = [
            re.split(r"[<>=!~\[ ]", line.strip(), maxsplit=1)[0].lower()
            for line in requirements.splitlines()
            if line.strip() and not line.strip().startswith("#")
        ]
        self.assertIn("google-genai", names)

    def test_readme_mentions_model_override(self):
        readme = (APP_DIR / "README.md").read_text(encoding="utf-8")
        self.assertIn("GEMINI_MODEL", readme)
        self.assertIn("Gemini 3.5 Flash-Lite", readme)


if __name__ == "__main__":
    unittest.main()
