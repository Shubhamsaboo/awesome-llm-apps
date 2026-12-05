import unittest

from utils import TicTacToeBoard


class TerminalBoardTests(unittest.TestCase):
    def test_victory_ends_available_moves_and_prevents_extra_tool_moves(self):
        board = TicTacToeBoard()
        for move in [(0, 0), (1, 0), (0, 1), (1, 1), (0, 2)]:
            self.assertTrue(board.make_move(*move)[0])
        before = [row[:] for row in board.board]
        player = board.current_player
        self.assertEqual(board.get_valid_moves(), [])
        self.assertFalse(board.make_move(1, 2)[0])
        self.assertEqual(board.board, before)
        self.assertEqual(board.current_player, player)
        self.assertEqual(board.check_winner(), "X")

    def test_unfinished_game_still_offers_and_accepts_empty_squares(self):
        board = TicTacToeBoard()
        self.assertTrue(board.make_move(1, 1)[0])
        self.assertEqual(len(board.get_valid_moves()), 8)
        self.assertNotIn((1, 1), board.get_valid_moves())
        self.assertTrue(board.make_move(0, 0)[0])


if __name__ == "__main__":
    unittest.main()
