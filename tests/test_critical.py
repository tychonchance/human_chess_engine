"""The perfect warning: flags a position by its best move's lead, whoever is playing."""

import chess
import pytest

from hce.hybrid import Candidate, Hybrid
from hce.triggers import Context, make_trigger


@pytest.fixture
def player():
    import chess.engine
    from hce.config import path
    h = Hybrid(1)
    h.warner = chess.engine.SimpleEngine.popen_uci(str(path("stockfish")))
    yield h
    h.warner.quit()


def test_lead_is_large_when_one_move_wins_and_small_at_the_start(player):
    player.board = chess.Board()
    assert player.lead() < 0.05
    player.board = chess.Board("3q3k/8/8/8/8/8/8/3RK3 w - - 0 1")  # take the loose queen, or lose to it
    assert player.lead() > 0.5
    assert player.lead() == player.lead()
    player.board = chess.Board("7k/8/8/8/8/8/5q2/7K w - - 0 1")  # no legal choice worth a warning
    assert player.board.legal_moves.count() < 2 and player.lead() == 0


def test_an_obvious_move_is_critical_but_not_a_surprise():
    def flagged(name, policy):
        ctx = Context(chess.Board(), [Candidate("e2e4", None, policy)], 3, [], None, None, lambda: 0.4)
        return make_trigger(name, 0.2).decide(ctx).critical
    assert flagged("critical", 0.95) and not flagged("surprise", 0.95) and flagged("surprise", 0.3)
