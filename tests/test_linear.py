import random

import chess
import numpy as np
import pytest

from hce import features
from hce.data import pack, unpack
from hce.interpret import Manual
from hce.linear import HEADS, Linear
from hce.manual import write


def design(blend, squares, seed=1):
    rng = random.Random(seed)

    def v(n):
        return [rng.randint(-60, 60) for _ in range(n)]
    heads = []
    for _ in HEADS[blend]:
        sq = ({"table": [v(32) for _ in range(6)]} if squares == "full" else
              {"piece": v(6), "rank": [v(8) for _ in range(6)], "file": [v(4) for _ in range(6)]})
        heads.append({"squares": sq, "features": {g: v(len(n)) for g, n in features.GROUPS.items()}})
    return Linear({"kind": "linear", "name": "random", "blend": blend, "squares": squares, "grain": 1,
                   "groups": list(features.GROUPS), "heads": heads})


def walk(n, seed=2):
    rng, board = random.Random(seed), chess.Board()
    for _ in range(n):
        if board.is_game_over():
            board = chess.Board()
        yield board, rng.choice(list(board.legal_moves))


DESIGNS = [(b, s) for b in HEADS for s in ("full", "rank and file")]


def test_arrays_and_integers_count_the_same():
    boards = [b.copy(stack=False) for b, m in walk(1500) if b.push(m) is None]
    one_by_one = np.array([np.subtract(*features.both_sides(b)) for b in boards])
    together = features.matrix(*unpack(np.array([np.frombuffer(pack(b), np.uint8) for b in boards])))
    assert (one_by_one == together).all() and (together != 0).any(0).sum() > 65


@pytest.mark.parametrize("blend,squares", DESIGNS)
def test_advancing_equals_starting_afresh_with_the_roots_phase(blend, squares):
    ev = design(blend, squares)
    root = None
    for i, (board, m) in enumerate(walk(600)):
        if i % 4 == 0 or not board.move_stack:
            state = root = ev.start(board)
        state = ev.advance(state, board, m)
        board.push(m)
        assert state.root is root and ev.score(state) == ev.score(ev.start(board, phase=root.phase))
        assert sum(ev.breakdown(board).values()) == ev.evaluate(board)


@pytest.mark.parametrize("blend,squares", DESIGNS)
def test_the_manual_alone_gives_the_same_score(blend, squares):
    ev = design(blend, squares)
    manual = Manual(write(ev))
    for board, m in walk(400, seed=3):
        board.push(m)
        assert manual.score(board.fen()) == ev.evaluate(board)


def test_a_leaf_is_charged_only_for_what_changed():
    ev, board = design("stage", "full"), chess.Board()
    root = ev.start(board)
    assert not ev.leaf_ops(root)
    quiet, pawn = (ev.leaf_ops(ev.advance(root, board, chess.Move.from_uci(u))) for u in ("g1f3", "e2e4"))
    assert quiet["test_pattern"] < pawn["test_pattern"]  # pawn features only after a pawn move
    assert quiet["recall_value"] == quiet["add_subtract"] > 0 and not quiet["multiply"]


def test_small_numbers_still_compare_in_centipawns():
    """A design memorised in tens of centipawns must mix with material counts and
    with the order setting, which are in centipawns."""
    import torch

    from hce.train import LinearModel, designs
    for name in ("p2-stage-split10", "p2-split"):
        model = LinearModel(designs()[name])
        with torch.no_grad():
            model.extra.zero_()
        ev = model.to_evaluator(name)
        queen_down = chess.Board("rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNB1KBNR w KQkq - 0 1")
        assert ev.evaluate(queen_down) / ev.unit == -900
