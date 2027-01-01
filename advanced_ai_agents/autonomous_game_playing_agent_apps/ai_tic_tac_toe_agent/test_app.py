"""Run with pytest; model replies are supplied locally without API calls."""

from pathlib import Path
from types import SimpleNamespace

import agents
import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest
from utils import EMPTY, TicTacToeBoard


class PausingPlayer:
    def __init__(self, content):
        self.content = content

    def run(self, *args, **kwargs):
        # Stop after this turn so Streamlit's rerun cannot start another move.
        st.session_state.game_paused = True
        return SimpleNamespace(content=self.content)


def play_one_turn(content, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "unused-test-key")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "unused-test-key")
    app = AppTest.from_file(str(Path(__file__).with_name("app.py")))
    app.session_state.game_started = True
    app.session_state.game_paused = False
    app.session_state.move_history = []
    app.session_state.game_board = TicTacToeBoard()
    app.session_state.player_x = PausingPlayer(content)
    app.session_state.player_o = PausingPlayer(content)
    app.run(timeout=30)
    assert not app.exception
    return app.session_state


@pytest.mark.parametrize("content", ["-1 2", "1 -2", "-1 -2", "-10 0"])
def test_negative_coordinates_do_not_place_a_different_move(content, monkeypatch):
    state = play_one_turn(content, monkeypatch)
    assert state.game_board.board == [[EMPTY] * 3 for _ in range(3)]
    assert state.game_board.current_player == "X"
    assert state.move_history == []


@pytest.mark.parametrize("content", ["1 2", "1, 2", "(1, 2)", "1-2"])
def test_valid_coordinates_still_place_the_requested_move(content, monkeypatch):
    state = play_one_turn(content, monkeypatch)
    assert state.game_board.board[1][2] == "X"
    assert state.game_board.current_player == "O"
    assert len(state.move_history) == 1
    assert state.move_history[0]["move"] == "1,2"


class ScriptedPlayer:
    def __init__(self, *moves):
        self.moves = iter(moves)

    def run(self, *args, **kwargs):
        return SimpleNamespace(content=next(self.moves))


class ThinkingPlayer:
    def run(self, *args, **kwargs):
        # Leave the page as it is drawn while a model call is pending.
        st.stop()


def start_game(monkeypatch, *games):
    for key in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GOOGLE_API_KEY"):
        monkeypatch.setenv(key, "unused-test-key")
    games = iter(games)
    monkeypatch.setattr(
        agents, "get_tic_tac_toe_players", lambda **kwargs: next(games)
    )
    app = AppTest.from_file(str(Path(__file__).with_name("app.py")), default_timeout=30)
    return click(app.run(), "Start Game")


def click(app, label):
    next(button for button in app.button if label in button.label).click()
    app.run()
    assert not app.exception
    return app


def page_text(app):
    return "\n".join(element.value for element in [*app.markdown, *app.success])


def test_choosing_the_next_model_does_not_rename_the_winner(monkeypatch):
    app = start_game(
        monkeypatch,
        (ScriptedPlayer("0 0", "0 1", "0 2"), ScriptedPlayer("1 0", "1 1")),
        (ThinkingPlayer(), ThinkingPlayer()),
    )
    won = "Player 1 (claude-sonnet-5.5-thinking) wins!"
    assert won in page_text(app)

    app.selectbox(key="model_p1").select("gemini-pro").run()
    text = page_text(app)
    assert won in text
    assert "claude-sonnet-5.5-thinking vs gpt-5.6-sol" in text
    assert "Player X: `claude-sonnet-5.5-thinking`" in text
    assert "gemini-pro" not in text

    click(app, "New Game")
    text = page_text(app)
    assert "gemini-pro vs gpt-5.6-sol" in text
    assert "Player 1 (gemini-pro)</b>: It's your turn" in text
    assert "Player X: `gemini-pro`" in text
    assert "claude-sonnet-5.5-thinking" not in text


def test_choosing_a_model_during_a_game_keeps_the_players_names(monkeypatch):
    app = start_game(monkeypatch, (PausingPlayer("0 0"), PausingPlayer("1 1")))
    app.selectbox(key="model_p2").select("gemini-pro").run()
    assert "Player 2 (gpt-5.6-sol)</b>: It's your turn" in page_text(app)

    click(app, "Resume")
    assert [move["player"] for move in app.session_state.move_history] == [
        "Player 1 (claude-sonnet-5.5-thinking)",
        "Player 2 (gpt-5.6-sol)",
    ]
