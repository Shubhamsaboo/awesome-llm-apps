"""Terminal chess positions must stop the real AutoGen conversation and tools."""

import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import autogen
import chess
import chess.svg
import streamlit as st
from streamlit.testing.v1 import AppTest


def finished_boards():
    mate = chess.Board()
    for move in ("f3", "e5", "g4", "Qh4#"):
        mate.push_san(move)
    repetition = chess.Board()
    for move in ("Nf3", "Nf6", "Ng1", "Ng8") * 4:
        repetition.push_san(move)
    return [
        mate,
        chess.Board("7k/5K2/6Q1/8/8/8/8/8 b - - 0 1"),
        chess.Board("8/8/8/8/8/4k3/8/4K3 w - - 0 1"),
        chess.Board("8/8/8/8/8/4k3/R7/4K3 w - - 150 76"),
        repetition,
    ]


class GameOverTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.agents = {}
        agent_class = autogen.ConversableAgent

        def create_agent(*args, **kwargs):
            agent = agent_class(*args, **kwargs)
            cls.agents[agent.name] = agent
            return agent

        with patch.object(autogen, "ConversableAgent", side_effect=create_agent):
            app = AppTest.from_file(str(Path(__file__).with_name("ai_chess_agent.py"))).run()
            app.sidebar.text_input[0].set_value("sk-offline-chess-test").run()
        if app.exception or app.error:
            raise AssertionError([element.value for element in [*app.exception, *app.error]])

    def state(self, board):
        return SimpleNamespace(board=board, made_move=False, board_svg=None, move_history=[])

    def test_terminal_positions_stop_players_and_game_master_before_model_calls(self):
        for board in finished_boards():
            with self.subTest(outcome=board.outcome()):
                self.assertTrue(board.is_game_over())
                with patch.object(st, "session_state", self.state(board)), patch.object(
                    autogen.OpenAIWrapper, "create", side_effect=AssertionError("Unexpected model call")
                ), patch.object(
                    autogen.ConversableAgent, "get_human_input", side_effect=AssertionError("Unexpected input prompt")
                ):
                    for name in ("Agent_White", "Agent_Black", "Game_Master"):
                        reply = self.agents[name].generate_reply(
                            messages=[{"role": "user", "content": "Your move."}],
                            sender=self.agents["Agent_Black" if name == "Agent_White" else "Agent_White"],
                        )
                        self.assertIsNone(reply)

    def test_sidebar_rerun_keeps_the_game_visible_until_reset(self):
        def play(**kwargs):
            self.agents["Game_Master"].execute_function(
                {"name": "execute_move", "arguments": '{"move":"e2e4"}'}
            )
            return SimpleNamespace(summary="White opened with e4.")

        app = AppTest.from_file(str(Path(__file__).with_name("ai_chess_agent.py"))).run()
        app.sidebar.text_input[0].set_value("offline-test").run()
        with patch.object(autogen.ConversableAgent, "initiate_chat", side_effect=play) as chat:
            app.button[0].click().run()
            self.assertFalse(app.error)
            history = list(app.session_state.move_history)
            self.assertEqual(len(history), 1)
            with patch.object(st, "image", wraps=st.image) as image:
                app.sidebar.number_input[0].set_value(7).run()
                text = [m.value for m in app.markdown]
                self.assertIn("White opened with e4.", text)
                self.assertIn("Move 1 by Agent White", text)
                opening = chess.svg.board(chess.Board(), size=300)
                boards = [call.args[0] for call in image.call_args_list]
                self.assertEqual(boards, [opening, *history])

                image.reset_mock()
                app.button[1].click().run()
                self.assertFalse(app.error)
                self.assertNotIn("White opened with e4.", [m.value for m in app.markdown])
                self.assertEqual(app.session_state.move_history, [])
                image.assert_called_once_with(opening)
            chat.assert_called_once()

    def test_move_tool_leaves_finished_games_unchanged_and_still_accepts_live_moves(self):
        master = self.agents["Game_Master"]
        for board in finished_boards()[2:]:
            with self.subTest(outcome=board.outcome()):
                state = self.state(board)
                before = board.fen()
                move = next(iter(board.legal_moves)).uci()
                with patch.object(st, "session_state", state):
                    _, result = master.execute_function({"name": "execute_move", "arguments": json.dumps({"move": move})})
                self.assertEqual(board.fen(), before)
                self.assertIn("Game is already over", result["content"])
                self.assertFalse(state.made_move)
                self.assertEqual(state.move_history, [])

        state = self.state(chess.Board())
        with patch.object(st, "session_state", state):
            _, result = master.execute_function({"name": "execute_move", "arguments": '{"move":"e2e4"}'})
        self.assertIn("from e2 to e4", result["content"])
        self.assertEqual(state.board.peek(), chess.Move.from_uci("e2e4"))
        self.assertTrue(state.made_move)
        self.assertEqual(len(state.move_history), 1)


if __name__ == "__main__":
    unittest.main()
