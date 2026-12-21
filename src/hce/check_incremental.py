"""Acceptance check: incremental scores equal full recomputation.

    python -m hce.check_incremental [sequences] [workers]

Each sequence plays 1-6 random legal moves from a random position, advancing the
state move by move. After every move the state and the single-move score change
must equal a full recomputation, and the breakdown must add up to the score at
the end of the sequence. Castling, en passant and promotions are counted to
show they were covered.
"""

from __future__ import annotations

import random
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor

import chess

from .evaluators import Material, SmallNet, Tapered


def evaluators():
    rng = random.Random(7)
    def tables():
        return [[rng.randint(-150, 1000) for _ in range(32)] for _ in range(6)]
    return [Material(), Tapered(tables(), tables(), "tapered-random"),
            SmallNet.random(hidden=(4, 4), seed=3)]


def shard(args) -> Counter:
    seed, n = args
    rng, evs, seen = random.Random(seed), evaluators(), Counter()
    board = chess.Board()
    for _ in range(n):
        if board.is_game_over() or len(board.move_stack) > 160:
            board = chess.Board()
        states = [e.start(board) for e in evs]
        for _ in range(rng.randint(1, 6)):
            legal = list(board.legal_moves)
            if not legal:
                break
            special = [m for m in legal if m.promotion or board.is_en_passant(m) or board.is_castling(m)]
            m = rng.choice(special if special and rng.random() < 0.3 else legal)
            seen["castling"] += board.is_castling(m)
            seen["en passant"] += board.is_en_passant(m)
            seen["promotion"] += bool(m.promotion)
            new = [e.advance(s, board, m) for e, s in zip(evs, states)]
            deltas = [e.score(b) - e.score(a) for e, a, b in zip(evs, states, new)]
            before = [e.score(s) for e, s in zip(evs, states)]
            board.push(m)
            for e, s, d, b in zip(evs, new, deltas, before):
                full = e.start(board)
                if full != s or e.score(full) != b + d:
                    seen[f"MISMATCH {e.name}"] += 1
            states = new
            seen["moves"] += 1
        for e, s in zip(evs, states):
            if sum(e.breakdown(board).values()) != e.score(s):
                seen[f"MISMATCH breakdown {e.name}"] += 1
        seen["sequences"] += 1
    return seen


def main(n: int = 1_000_000, workers: int = 7) -> int:
    size = 5_000
    total = Counter()
    with ProcessPoolExecutor(workers) as ex:
        for c in ex.map(shard, [(i, size) for i in range(-(-n // size))]):
            total += c
    print(dict(total))
    bad = sum(v for k, v in total.items() if k.startswith("MISMATCH"))
    print(f"{bad} mismatches in {total['sequences']} sequences")
    return bad


if __name__ == "__main__":
    sys.exit(bool(main(*(int(a) for a in sys.argv[1:]))))
