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


def test_an_unsure_player_plays_the_favourite_unless_warned(monkeypatch):
    def played(lead, favourite):
        h = Hybrid(1)
        h.opts |= {"trigger": "surprise", "threshold": "0.05", "decider": "judge", "favourite": favourite}
        monkeypatch.setattr(h, "intuition", lambda: ("a2a3", [Candidate(m, None, 0.3) for m in ("e2e4", "d2d4", "g1f3")]))
        monkeypatch.setattr(h, "lead", lambda: lead)
        monkeypatch.setattr(h, "judge_scores", lambda ms: {chess.Move.from_uci("d2d4"): 0.6, **{m: 0.5 for m in ms if m.uci() != "d2d4"}})
        return h.choose().uci()
    assert played(0.0, "0") == "a2a3"
    assert played(0.0, "0.63") == "e2e4"
    assert played(0.4, "0.63") == "d2d4"


def test_a_stockfish_player_thinks_longer_only_when_warned(monkeypatch):
    from types import SimpleNamespace
    from hce.hybrid import Hybrid
    h, asked = Hybrid(1), []
    h.log = None
    h.opts |= {"nodes": "900", "decider": "longer", "longer": "8", "trigger": "critical", "threshold": "0.2"}
    h.player = SimpleNamespace(play=lambda board, limit: asked.append(limit.nodes) or SimpleNamespace(move=chess.Move.from_uci("e2e4")))
    for lead in (0.1, 0.3):
        monkeypatch.setattr(h, "lead", lambda: lead)
        h.choose()
    assert asked == [900, 7200]


def test_a_hidden_warning_needs_a_first_thought_that_is_wrong(monkeypatch):
    from types import SimpleNamespace
    from hce.hybrid import Hybrid
    h, asked = Hybrid(1), []
    h.log, h.best = None, chess.Move.from_uci("d2d4")
    h.opts |= {"nodes": "900", "decider": "longer", "longer": "8", "trigger": "hidden", "threshold": "0.06"}
    h.player = SimpleNamespace(play=lambda board, limit: asked.append(limit.nodes) or SimpleNamespace(move=chess.Move.from_uci("e2e4")))
    for lead, thought in ((0.3, "d2d4"), (0.3, "e2e4"), (0.01, "e2e4")):
        monkeypatch.setattr(h, "lead", lambda: lead)
        h.warner = SimpleNamespace(play=lambda board, limit, game: SimpleNamespace(move=chess.Move.from_uci(thought)))
        h.choose()
    assert asked == [900, 7200, 900]


def test_the_simplest_warning_is_a_legal_capture():
    from hce.triggers import Context, make_trigger
    for fen, warned in ((chess.STARTING_FEN, False), ("4k3/8/8/3p4/4P3/8/8/4K3 w - - 0 1", True)):
        assert make_trigger("capture").decide(Context(chess.Board(fen), [], 0, [], None, None)).critical == warned
        assert make_trigger("men", 12).decide(Context(chess.Board(fen), [], 0, [], None, None)).critical != warned


def test_a_time_plan_spends_more_before_the_endgame():
    from types import SimpleNamespace
    from hce.hybrid import Hybrid
    h, asked = Hybrid(1), []
    h.log = None
    h.opts |= {"nodes": "100", "decider": "longer", "longer": "2", "early": "4", "trigger": "capture"}
    h.player = SimpleNamespace(play=lambda board, limit: asked.append(limit.nodes) or SimpleNamespace(move=chess.Move.from_uci("e1d1")))
    for fen in (chess.STARTING_FEN, "4k3/8/8/3p4/4P3/8/8/4K3 w - - 0 1"):  # many men; few, with a capture
        h.board = chess.Board(fen)
        h.choose()
    assert asked == [400, 200]


def test_an_unsettled_player_is_one_that_changed_its_mind():
    from types import SimpleNamespace
    from hce.hybrid import Hybrid
    h, asked = Hybrid(1), []
    h.log = None
    h.opts |= {"nodes": "900", "decider": "longer", "longer": "8", "trigger": "unsettled"}
    h.player = SimpleNamespace(play=lambda board, limit: asked.append(limit.nodes) or SimpleNamespace(move=chess.Move.from_uci("e2e4")))
    for halfway in ("e2e4", "d2d4"):
        h.warner = SimpleNamespace(play=lambda board, limit, game: SimpleNamespace(
            move=chess.Move.from_uci(halfway if limit.nodes == 450 else "e2e4")))
        h.choose()
    assert asked == [900, 7200]


def test_a_maia_player_looks_ahead_with_its_own_judgement():
    # White's favourite, Qxf7+, loses the queen; its own judgement one move later says so.
    from types import SimpleNamespace
    from hce.hybrid import Hybrid

    class Maia:
        def query(self, board):
            self.value = 0.9 if board.turn == chess.BLACK and not board.queens & board.occupied_co[chess.WHITE] else 0.5
            if board.is_check():
                self.value = 0.4  # before the capture is seen, the check looks good for White
                return None, [("e8f7", 1.0)]
            if not board.queens & board.occupied_co[chess.WHITE]:
                self.value = 0.05
            return None, [(m.uci(), 0.1) for m in list(board.legal_moves)[:3]]
    h = Hybrid(1)
    h.board = chess.Board("4k3/5p2/8/7Q/8/8/P7/4K3 w - - 0 1")
    h.maia, h.shared, h.log = Maia(), True, None
    cands = [Candidate("h5f7", None, 0.7), Candidate("h5d1", None, 0.3)]
    h.opts |= {"ahead": "1", "trust": "0.01"}
    assert h.think_longer(cands)[0] == chess.Move.from_uci("h5f7")
    h.opts["ahead"] = "2"
    assert h.think_longer(cands)[0] == chess.Move.from_uci("h5d1")
    h.opts["trust"] = "inf"
    assert h.think_longer(cands)[1]["odds"] == [0.7, 0.3]
