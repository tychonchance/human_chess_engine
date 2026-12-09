import chess
import pytest

from hce.hybrid import Candidate
from hce.triggers import TRIGGERS, Context, make_trigger


def ctx(fen=chess.STARTING_FEN, policy=0.4):
    board = chess.Board(fen)
    cands = [Candidate("e2e4", 0.5, policy), Candidate("d2d4", 0.45, 0.3)]
    pool = [chess.Move.from_uci(c.move) for c in cands]
    scores = {pool[0]: 0.5, pool[1]: 0.6}
    return Context(board, cands, 2, pool, pool[0], lambda ms: {m: scores.get(m, 0.0) for m in ms})


def test_every_trigger_is_registered_and_runs():
    for name in TRIGGERS:
        d = make_trigger(name, 0.05).decide(ctx())
        assert isinstance(d.critical, bool) and d.human_seconds >= 0


def test_unknown_trigger_is_rejected():
    with pytest.raises(ValueError):
        make_trigger("nope")


def test_policy_threshold():
    assert make_trigger("policy", 0.63).decide(ctx(policy=0.5)).critical
    assert not make_trigger("policy", 0.63).decide(ctx(policy=0.7)).critical


def test_oracle_sees_the_better_candidate():
    assert make_trigger("oracle", 0.05).decide(ctx()).critical
    assert not make_trigger("oracle", 0.2).decide(ctx()).critical


def test_rule_fires_in_check_and_is_charged():
    d = make_trigger("rule").decide(ctx("4k3/8/8/8/8/8/4q3/4K3 w - - 0 1"))
    assert d.critical and d.human_seconds == 30.0
