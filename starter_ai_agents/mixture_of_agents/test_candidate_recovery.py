import threading
from unittest.mock import Mock

import pytest
from groq import GroqError

import critique as app


def candidates(monkeypatch, responses):
    responses = iter(responses)
    lock = threading.Lock()
    synthesis = []

    def complete(_client, messages, temperature):
        if temperature == 0.2:
            synthesis.append(messages[0]["content"])
            return "synthesized"
        with lock:
            response = next(responses)
        if isinstance(response, Exception):
            raise response
        return response

    monkeypatch.setattr(app, "_one_completion", complete)
    warning = Mock()
    monkeypatch.setattr(app.st, "warning", warning)
    return synthesis, warning


def test_two_successful_candidates_survive_a_provider_failure(monkeypatch):
    synthesis, warning = candidates(monkeypatch, [GroqError("unavailable"), "first", "second"])
    assert app.generate_initial_answer(object(), "question") == "synthesized"
    assert len(synthesis) == 1
    assert "given 2 candidate answers" in synthesis[0]
    assert "first" in synthesis[0] and "second" in synthesis[0]
    warning.assert_called_once()


def test_one_usable_candidate_needs_no_extra_synthesis_call(monkeypatch):
    synthesis, warning = candidates(monkeypatch, [None, "only usable answer", "  "])
    assert app.generate_initial_answer(object(), "question") == "only usable answer"
    assert synthesis == []
    warning.assert_called_once()


@pytest.mark.parametrize("responses", [
    [GroqError("one"), GroqError("two"), GroqError("three")], [None, "", "  "],
])
def test_all_failed_candidates_stop_before_synthesis(monkeypatch, responses):
    synthesis, _ = candidates(monkeypatch, responses)
    with pytest.raises(RuntimeError, match="All initial answer candidates failed") as caught:
        app.generate_initial_answer(object(), "question")
    assert caught.value.__cause__ is not None
    assert synthesis == []


def test_three_successful_candidates_keep_the_full_synthesis(monkeypatch):
    synthesis, warning = candidates(monkeypatch, ["first", "second", "third"])
    assert app.generate_initial_answer(object(), "question") == "synthesized"
    assert len(synthesis) == 1
    assert "given 3 candidate answers" in synthesis[0]
    assert all(text in synthesis[0] for text in ("first", "second", "third"))
    warning.assert_not_called()


def test_critique_mode_preserves_history_across_reruns(monkeypatch):
    from pathlib import Path
    from streamlit.testing.v1 import AppTest

    monkeypatch.setenv("GROQ_API_KEY", "offline")
    complete = Mock(side_effect=["a", "b", "c", "original", "issue", "revision"])
    monkeypatch.setattr(app, "_one_completion", complete)
    ui = AppTest.from_file(str(Path(__file__).with_name("mixture-of-agents.py"))).run()
    ui.radio[0].set_value("Critique and revise").run()
    ui.slider[0].set_value(1)
    ui.text_area[0].input("What is a tree?")
    ui.button[0].click().run()
    ui.run()
    assert not ui.exception
    assert complete.call_count == 6
    assert {"original", "issue", "revision"} <= {item.value for item in ui.markdown}
    assert "issue" in complete.call_args.args[1][0]["content"]
