from collections import Counter

import chess
import pytest

from hce.calc import MATE, MaxCalculation, Settings, alpha_beta, pattern_seconds
from hce.cost import Ledger, OutOfTime
from hce.evaluators import Material
from hce.timing import STRATEGIES, choose_pattern, make_strategy


def everything(board):
    """An 'intuition' that proposes every legal move."""
    def propose(line):
        b = board.copy()
        for m in line:
            b.push(m)
        return [(m, 1.0) for m in b.legal_moves]
    return propose


def run(fen, pattern, limit=None, **settings):
    board = chess.Board(fen)
    ledger = Ledger(limit)
    moves = list(board.legal_moves)
    res = MaxCalculation(Material(), everything(board), Settings(**settings), ledger).run(
        board, moves, moves[0], pattern)
    assert board.fen() == chess.Board(fen).fen()  # the caller's board is untouched
    return res, ledger


MIDGAME = "r1bqkbnr/pppp1ppp/2n5/4p3/2B1P3/5N2/PPPP1PPP/RNBQK2R b KQkq - 3 3"


@pytest.mark.parametrize("fen", [MIDGAME, "4k3/8/8/3q4/4P3/8/8/4K2R w K - 0 1"])
@pytest.mark.parametrize("depth", [1, 2])
def test_full_width_pattern_equals_alpha_beta(fen, depth):
    res, _ = run(fen, (99,) * depth, recaptures=False)
    assert max(res.scores.values()) == alpha_beta(chess.Board(fen), Material(), depth)


def test_finds_mate_and_reports_it_for_both_colours():
    res, _ = run("6k1/5ppp/8/8/8/8/8/R5K1 w - - 0 1", (99, 99))
    assert res.move.uci() == "a1a8" and res.scores[res.move] == MATE - 1
    res, _ = run("r5k1/8/8/8/8/8/5PPP/6K1 b - - 0 1", (99, 99))
    assert res.move.uci() == "a8a1" and res.scores[res.move] == MATE - 1


def test_recaptures_stop_a_bad_exchange():
    # Qxd5 wins a pawn until ...exd5 takes the queen back.
    fen = "4k3/8/4p3/3p4/8/8/3Q4/4K3 w - - 0 1"
    take = chess.Move.from_uci("d2d5")
    assert run(fen, (99,), recaptures=False)[0].scores[take] == 900 - 100
    assert run(fen, (99,))[0].scores[take] == 0 - 100 + 0


def test_margin_keeps_the_intuitive_move():
    fen = "4k3/8/8/3p4/4P3/8/8/4K3 w - - 0 1"
    take = chess.Move.from_uci("e4d5")
    assert run(fen, (99,))[0].move == take
    assert run(fen, (99,), margin=150)[0].move != take


def test_running_out_of_time_plays_the_intuitive_move():
    res, ledger = run(MIDGAME, (3, 3), limit=100.0)
    assert not res.finished and res.move == list(chess.Board(MIDGAME).legal_moves)[0]
    assert ledger.seconds == 100.0


def test_ledger_matches_the_plan_when_nothing_is_captured():
    board = chess.Board()
    quiet = [chess.Move.from_uci(m) for m in ("g1f3", "b1c3", "e2e3")]
    def propose(line):
        return [(chess.Move.from_uci(m), 1.0) for m in ("g8f6", "b8c6", "e7e6")]
    ledger = Ledger()
    MaxCalculation(Material(), propose, Settings(prune=False), ledger).run(board, quiet, quiet[0], (3, 3))
    plan = pattern_seconds((3, 3), Material())
    assert ledger.ops["make_unmake_move"] == 12 and ledger.ops["propose_candidates"] == 3
    assert ledger.seconds == plan


def test_expected_backup_weights_replies():
    board = chess.Board("4k3/8/8/3p4/4P3/8/8/4K3 w - - 0 1")
    def propose(line):
        return [(chess.Move.from_uci("d5e4"), 0.25), (chess.Move.from_uci("e8e7"), 0.75)]
    king = chess.Move.from_uci("e1e2")
    score = {}
    for backup in ("best", "expected"):
        score[backup] = MaxCalculation(Material(), propose, Settings(backup=backup), Ledger()).run(
            board, [king], king, (1, 2)).scores[king]
    assert score == {"best": -100, "expected": -25}


def test_slips_are_repeatable_and_off_by_default():
    exact = run(MIDGAME, (99, 3), prune=False)[0].scores
    a, b = (run(MIDGAME, (99, 3), prune=False, error_rate=0.5)[0].scores for _ in range(2))
    assert a == b != exact


def test_ledger_never_passes_its_limit():
    ledger = Ledger(limit=10)
    ledger.charge(Counter(add_subtract=3))
    with pytest.raises(OutOfTime):
        ledger.charge(Counter(add_subtract=1))
    assert ledger.seconds == 10


def test_strategies_respect_the_time_left():
    for name in STRATEGIES:
        s = make_strategy(name, 5)
        left = 5 * 3600.0
        for i in range(60):
            a = s.allowance(left, (i % 10) / 10)
            assert 0 <= a <= left
            left -= a


def test_choose_pattern():
    cost = {"small": 100, "medium": 200, "large": 900}
    assert choose_pattern(50, cost) is None
    assert choose_pattern(250, cost) == "medium"
    assert choose_pattern(9999, cost) == "large"


def test_pruning_never_changes_the_choice():
    import random
    rng, board, saved = random.Random(5), chess.Board(), 0
    for _ in range(150):
        if board.is_game_over():
            board = chess.Board()
        board.push(rng.choice(list(board.legal_moves)))
        moves = list(board.legal_moves)[:4]
        if len(moves) < 2:
            continue
        for margin in (0, 50):
            got = []
            for prune in (True, False):
                ledger = Ledger()
                res = MaxCalculation(Material(), everything(board), Settings(margin=margin, prune=prune), ledger).run(
                    board, moves, moves[-1], (4, 4, 3))
                got.append((res.move, ledger.seconds))
            assert got[0][0] == got[1][0]
            saved += got[1][1] - got[0][1]
    assert saved > 0


def test_order_gives_the_first_candidate_a_head_start():
    board = chess.Board("4k3/8/8/3p4/4P3/8/8/4K3 w - - 0 1")
    quiet, takes = chess.Move.from_uci("e1e2"), chess.Move.from_uci("e4d5")

    def choose(order, prune):
        return MaxCalculation(Material(), lambda line: [(chess.Move.from_uci("e8e7"), 1.0)],
                              Settings(order=order, prune=prune), Ledger()).run(board, [quiet, takes], takes, (2, 1)).move
    for prune in (True, False):
        assert choose((50,), prune) == takes and choose((150,), prune) == quiet
