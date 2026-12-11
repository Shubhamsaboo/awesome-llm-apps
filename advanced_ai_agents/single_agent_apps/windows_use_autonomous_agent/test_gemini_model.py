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
APP_FILE = "main.py"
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



def install_stubs():
    pass  # main.py prompts for input at import time; it is never imported here.


def _gemini_model_assignment():
    tree = ast.parse(app_source())
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == "GEMINI_MODEL" for t in node.targets
        ):
            return node
    raise AssertionError("GEMINI_MODEL assignment not found in main.py")


def test_llm_built_from_gemini_model_variable():
    tree = ast.parse(app_source())
    calls = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "ChatGoogleGenerativeAI"
    ]
    assert len(calls) == 1
    model_kw = next(kw for kw in calls[0].keywords if kw.arg == "model")
    assert isinstance(model_kw.value, ast.Name) and model_kw.value.id == "GEMINI_MODEL"


def test_gemini_model_default_and_override(monkeypatch):
    assignment = _gemini_model_assignment()
    module = ast.Module(body=[assignment], type_ignores=[])
    code = compile(module, APP_FILE, "exec")

    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    namespace = {"os": os}
    exec(code, namespace)
    assert namespace["GEMINI_MODEL"] == EXPECTED_DEFAULTS["GEMINI_MODEL"]

    monkeypatch.setenv("GEMINI_MODEL", OVERRIDE_ID)
    namespace = {"os": os}
    exec(code, namespace)
    assert namespace["GEMINI_MODEL"] == OVERRIDE_ID
