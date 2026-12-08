from pathlib import Path

import pytest

import app


@pytest.fixture(autouse=True)
def reset_llm_clients(monkeypatch):
    for name in ("LLM_API_KEY", "LLM_BASE_URL", "MODEL_FAST", "MODEL_PRO"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    app.reset_clients()
    yield
    app.reset_clients()


def test_default_fast_model():
    assert app.llm.flash().model_name == "gpt-6.1-terra"


def test_fast_model_environment_override(monkeypatch):
    monkeypatch.setenv("MODEL_FAST", "my-fast-model")

    assert app.llm.flash().model_name == "my-fast-model"


@pytest.mark.parametrize("filename", ["README.md", ".env.example"])
def test_documented_fast_default_matches_app(filename):
    path = Path(__file__).with_name(filename)

    assert path.exists()
    text = path.read_text(encoding="utf-8")
    assert text
    assert app.DEFAULT_MODEL_FAST in text
