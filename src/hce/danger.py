"""The checks of hce.alarm on one board, for the simulated players: how likely a player is to go wrong.

`questions` gives the costly mistakes expected in 40 such moves, by the yes/no questions in
weights/alarm-questions.json; `network` the output of the 2-unit network in weights/alarm-2.json.
"""

from __future__ import annotations

import json
from functools import cache

import chess

from .config import ROOT
from .triggers import LEVEL, _under_threat, attack_count

QUESTIONS, NETWORK = (ROOT / f"weights/alarm-{n}.json" for n in ("questions", "2"))


@cache
def loaded(file) -> dict:
    return json.loads(file.read_text())


def answers(b: chess.Board) -> dict[str, int]:
    """What a person reads off the board, as in hce.accuracy.parts."""
    us, king, legal = b.turn, b.king(b.turn), list(b.legal_moves)
    zone = chess.SquareSet(chess.BB_KING_ATTACKS[king]) | chess.SquareSet.from_square(king)
    count, apart = attack_count(b)
    took = False
    if b.move_stack:
        last = b.pop()
        took = b.is_capture(last)
        b.push(last)
    return {"level material": int(apart <= LEVEL), "attacks": count, "men": chess.popcount(b.occupied), "in check": int(b.is_check()),
            "just captured": int(took), "my captures": sum(b.is_capture(m) for m in legal), "my checks": sum(b.gives_check(m) for m in legal),
            "my men in danger": sum(b.piece_type_at(s) != chess.KING and _under_threat(b, s) for s in chess.SquareSet(b.occupied_co[us])),
            "men near my king": len(set().union(*(b.attackers(not us, s) for s in zone)))}


def questions(b: chess.Board) -> float:
    a = answers(b)
    return next(v for path, v in loaded(QUESTIONS)["paths"] if all((a[n] < cut) == (word == "under") for n, word, cut in path))


def network(b: chess.Board) -> int:
    if b.turn == chess.BLACK:
        b = b.mirror()
    inputs = [(p.piece_type - 1 + (0 if p.color else 6)) * 64 + sq for sq, p in b.piece_map().items()]
    for i, (king, k, rook, r) in enumerate(((chess.E1, "K", chess.H1, "R"), (chess.E1, "K", chess.A1, "R"), (chess.E8, "k", chess.H8, "r"), (chess.E8, "k", chess.A8, "r"))):
        if str(b.piece_at(king)) == k and str(b.piece_at(rook)) == r:
            inputs.append(768 + i)
    n = loaded(NETWORK)
    return n["c"] + sum(v * max(0, bias + sum(w[i] for i in inputs)) for w, bias, v in zip(n["w"], n["b"], n["v"]))
