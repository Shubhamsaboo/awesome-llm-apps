"""Run the Streamlit chat flow with only the routing/model boundary replaced."""

from copy import deepcopy
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace

import pytest
from streamlit.testing.v1 import AppTest


@pytest.fixture
def chat(monkeypatch):
    requests = []

    def complete(**kwargs):
        requests.append(deepcopy(kwargs))
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=f"Reply {len(requests)}"))],
            model="selected-model",
        )

    controller = ModuleType("routellm.controller")
    controller.Controller = lambda **kwargs: SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=complete))
    )
    monkeypatch.setitem(sys.modules, "routellm", ModuleType("routellm"))
    monkeypatch.setitem(sys.modules, "routellm.controller", controller)
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setenv("TOGETHERAI_API_KEY", "test-key")
    app = AppTest.from_file(str(Path(__file__).with_name("mixture-of-agents.py"))).run()
    assert not app.exception
    app.radio[0].set_value("Route one model").run()
    assert not app.exception
    return app, requests


def test_second_turn_sends_history_without_ui_metadata(chat):
    app, requests = chat
    app.chat_input[0].set_value("Remember that my color is blue.").run()
    assert not app.exception
    app.chat_input[0].set_value("What color did I choose?").run()
    assert not app.exception

    assert requests[0]["messages"] == [
        {"role": "user", "content": "Remember that my color is blue."},
    ]
    assert requests[1]["messages"] == [
        {"role": "user", "content": "Remember that my color is blue."},
        {"role": "assistant", "content": "Reply 1"},
        {"role": "user", "content": "What color did I choose?"},
    ]
    assert app.session_state["messages"][1]["model"] == "selected-model"
    assert app.session_state["messages"][3]["model"] == "selected-model"
    assert sum(item.value == "Model used: selected-model" for item in app.caption) == 2


def test_rerender_does_not_send_another_model_request(chat):
    app, requests = chat
    app.chat_input[0].set_value("Hello").run()
    assert not app.exception
    app.run()
    assert not app.exception
    assert len(requests) == 1
    assert len(app.session_state["messages"]) == 2
