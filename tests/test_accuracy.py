"""Clock times from published games, and the accuracy and time of checks for critical positions."""

import chess
import numpy as np
import pytest

from hce import accuracy, habits
from hce.triggers import rule_trigger

GAME = """[White "A"]
[Black "B"]
[WhiteElo "2500"]
[BlackElo "2400"]
[TimeControl "90 min + 30 sec / 30 min after 40 moves"]
[Variant "Standard"]

1. e4 { [%eval 0.2] [%clk 1:30:00] } 1... e5 { [%eval 0.1] [%clk 1:30:10] } 2. Nf3 { [%eval 0.2] [%clk 1:28:30] } 2... f6? { [%eval 1.5] } { Mistake. Nc6 was best. } { [%clk 1:30:35] } 3. Nxe5 { [%eval 1.4] [%clk 1:58:30] } *
"""


@pytest.mark.parametrize("text, seconds", [("90+30", 30), ("90 min + 30 sec / 30 min after 40 moves", 30), ("15' + 10''", 10), ("90 minutes", None),
                                           ("40 moves in 90 minutes, plus 30 minutes, plus 30 seconds per move from move 1", 30), ("40/6600:1800+30", 30)])
def test_the_increment_is_read_from_the_header(text, seconds):
    assert habits.increment(text) == seconds


def test_time_spent_is_the_fall_in_the_clock_plus_the_increment():
    rows = habits.moves(GAME)
    assert [r[6] for r in rows] == [-1, -1, 120, 5, -1]  # the first moves, and the one where 30 minutes were added, are unknown
    assert [r[8] for r in rows] == [habits.NO_EVAL, 20, 10, 20, 150]
    assert [r[5] for r in rows][:2] == ["A", "B"] and rows[0][3] is True


def test_a_game_whose_clocks_disagree_with_its_increment_is_left_out():
    assert habits.moves(GAME.replace("+ 30 sec /", "+ 5 sec /")) == "the clocks disagree with the increment"


def test_the_rule_from_the_parts_is_the_manuals_rule():
    rng, board, boards = np.random.default_rng(0), chess.Board(), []
    for _ in range(300):
        moves = list(board.legal_moves)
        board = chess.Board() if not moves or board.is_game_over() else board
        board.push(list(board.legal_moves)[rng.integers(board.legal_moves.count())])
        if board.legal_moves.count():
            boards.append(board.fen())
    x = np.array([accuracy.parts((f, False)) for f in boards], float)
    assert (accuracy.rule(x) == [rule_trigger(chess.Board(f)) for f in boards]).all()
    assert accuracy.seconds(x)["the manual's rule"].max() <= 30


def test_accuracy_is_the_chance_of_ranking_a_critical_position_higher():
    y = np.array([True, True, False, False])
    assert accuracy.accuracy(np.array([4.0, 3, 2, 1]), y)[0] == 1
    assert accuracy.accuracy(np.array([1.0, 1, 1, 1]), y)[0] == 0.5
    assert accuracy.accuracy(np.array([4.0, 1, 3, 2]), y)[0] == 0.5
    assert accuracy.flagged(np.array([4.0, 3, 2, 1]), 0.25).tolist() == [True, False, False, False]
