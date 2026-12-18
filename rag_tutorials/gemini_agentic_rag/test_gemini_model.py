"""Offline tests for the Gemini model configuration.

Google shut down the Gemini 2.0 model IDs this app used to hardcode
(gemini-2.0-flash / -001 / -exp / -thinking-exp-01-21 and gemini-exp-1206;
see https://ai.google.dev/gemini-api/docs/deprecations). The app now reads
the model from the GEMINI_MODEL environment variable with a current default.

These tests run with no API key and no network: third-party modules
(streamlit, agno, ...) are stubbed in sys.modules before the app module is
imported by path, and model construction is captured instead of executed.

Run: python -m pytest test_gemini_model.py -v
"""

import ast
import importlib.util
import os
import sys
import types
from pathlib import Path

import pytest

APP_DIR = Path(__file__).resolve().parent
APP_FILE = "agentic_rag_gemini.py"
EXPECTED_DEFAULTS = {"GEMINI_MODEL": "gemini-3.6-flash"}

DEAD_IDS = [
    "gemini-2.0-flash",
    "gemini-2.0-flash-001",
    "gemini-2.0-flash-exp",
    "gemini-2.0-flash-thinking-exp-01-21",
    "gemini-2.0-pro-exp-02-05",
    "gemini-exp-1206",
    "google/gemini-2.0-flash-001",
]
OVERRIDE_ID = "gemini-custom-test-model"


def app_source() -> str:
    return (APP_DIR / APP_FILE).read_text(encoding="utf-8")


def test_no_retired_model_ids_remain():
    text = app_source()
    for dead in DEAD_IDS:
        assert dead not in text, f"retired model id {dead} still present in {APP_FILE}"


def test_gemini_model_default_is_current():
    tree = ast.parse(app_source())
    defaults = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call):
            func = node.value.func
            if isinstance(func, ast.Attribute) and func.attr == "getenv" and node.value.args:
                env_name = ast.literal_eval(node.value.args[0])
                if env_name in ("GEMINI_MODEL", "GEMINI_PRO_MODEL"):
                    defaults[env_name] = ast.literal_eval(node.value.args[1])
    assert defaults == EXPECTED_DEFAULTS


def load_app(monkeypatch, env_value, name):
    """Import the app module by path with stubs installed and env set."""
    if env_value is None:
        monkeypatch.delenv("GEMINI_MODEL", raising=False)
        monkeypatch.delenv("GEMINI_PRO_MODEL", raising=False)
    else:
        monkeypatch.setenv("GEMINI_MODEL", env_value)
        monkeypatch.setenv("GEMINI_PRO_MODEL", env_value)
    install_stubs()
    spec = importlib.util.spec_from_file_location(name, APP_DIR / APP_FILE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module



class SessionState(dict):
    """Stands in for st.session_state (dict + attribute access)."""

    def __getattr__(self, name):
        try:
            return self[name]
        except KeyError:
            raise AttributeError(name) from None

    def __setattr__(self, name, value):
        self[name] = value


class _Ctx:
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class _Sidebar(_Ctx):
    def __getattr__(self, name):
        return _streamlit_callable(name)


def _streamlit_callable(name):
    def call(*args, **kwargs):
        if name in ("text_input", "text_area", "chat_input"):
            return kwargs.get("value", "")
        if name in ("button", "checkbox"):
            return False
        if name == "slider":
            return kwargs.get("value", 0.0)
        if name == "file_uploader":
            return None
        if name == "columns":
            spec = args[0] if args else 2
            count = spec if isinstance(spec, int) else len(spec)
            return [_Ctx() for _ in range(count)]
        if name in ("spinner", "chat_message", "expander", "form", "container"):
            return _Ctx()
        return None

    return call


def make_streamlit_stub():
    st = types.ModuleType("streamlit")
    st.session_state = SessionState()
    st.sidebar = _Sidebar()

    def __getattr__(name):
        return _streamlit_callable(name)

    st.__getattr__ = __getattr__
    return st


class FakeModel:
    """Captures model construction kwargs instead of calling any API."""

    calls = []

    def __init__(self, *args, **kwargs):
        self.kwargs = kwargs
        self.id = kwargs.get("id") or kwargs.get("model")
        FakeModel.calls.append(self)


class FakeAgent:
    def __init__(self, *args, **kwargs):
        self.kwargs = kwargs
        self.model = kwargs.get("model")


def stub_module(name, **attrs):
    mod = types.ModuleType(name)
    for key, value in attrs.items():
        setattr(mod, key, value)
    sys.modules[name] = mod
    return mod


def dummy_class(name):
    return type(name, (), {"__init__": lambda self, *a, **k: None})



def install_stubs():
    sys.modules["streamlit"] = make_streamlit_stub()
    genai = stub_module("google.genai", Client=dummy_class("Client"))
    stub_module("google", genai=genai)
    stub_module("google.genai.types", EmbedContentConfig=dummy_class("EmbedContentConfig"))
    stub_module("bs4")
    stub_module("agno")
    stub_module("agno.agent", Agent=FakeAgent)
    stub_module("agno.models")
    stub_module("agno.models.google", Gemini=FakeModel)
    stub_module("agno.tools")
    stub_module("agno.tools.exa", ExaTools=dummy_class("ExaTools"))
    stub_module("langchain_community")
    stub_module(
        "langchain_community.document_loaders",
        PyPDFLoader=dummy_class("PyPDFLoader"),
        WebBaseLoader=dummy_class("WebBaseLoader"),
    )
    stub_module(
        "langchain_text_splitters",
        RecursiveCharacterTextSplitter=dummy_class("RecursiveCharacterTextSplitter"),
    )
    stub_module("langchain_qdrant", QdrantVectorStore=dummy_class("QdrantVectorStore"))
    stub_module("qdrant_client", QdrantClient=dummy_class("QdrantClient"))
    stub_module(
        "qdrant_client.models",
        Distance=dummy_class("Distance"),
        VectorParams=dummy_class("VectorParams"),
    )
    stub_module("langchain_core")
    stub_module("langchain_core.embeddings", Embeddings=type("Embeddings", (), {}))


def _all_agent_model_ids(app):
    # search_domains is only assigned at module level when web search is
    # enabled in the sidebar; mirror that state for the factory call.
    if not hasattr(app, "search_domains"):
        app.search_domains = []
    agents = [
        app.get_query_rewriter_agent(),
        app.get_web_search_agent(),
        app.get_rag_agent(),
    ]
    return [agent.model.id for agent in agents]


def test_model_construction_uses_current_default(monkeypatch):
    FakeModel.calls = []
    app = load_app(monkeypatch, None, "app_default")
    assert _all_agent_model_ids(app) == [EXPECTED_DEFAULTS["GEMINI_MODEL"]] * 3


def test_model_construction_honors_env_override(monkeypatch):
    FakeModel.calls = []
    app = load_app(monkeypatch, OVERRIDE_ID, "app_override")
    assert _all_agent_model_ids(app) == [OVERRIDE_ID] * 3
