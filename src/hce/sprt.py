"""Sequential probability ratio test on game pairs, for yes/no decisions.

Tests "A is stronger than B by elo1" against "by elo0". Both games of a
colour-reversed pair share an opening, so the pair is the unit: its score (0 to
2 points) is treated as one draw, and the log-likelihood ratio uses the normal
approximation with the variance seen in the pairs (the generalised SPRT that
fishtest uses). Accept elo1 above log((1 - beta) / alpha), elo0 below
log(beta / (1 - alpha)).
"""

from __future__ import annotations

import math
from pathlib import Path

from . import players
from .matches import MatchSpec
from .ratings import read_games


def expected(elo: float) -> float:
    return 1 / (1 + 10 ** (-elo / 400))


def pair_scores(pgns: list[Path], name: str) -> list[float]:
    """Each complete pair's score for `name`, as a share of 2 points."""
    pairs: dict = {}
    for white, _, pts, pid in read_games(pgns):
        pairs.setdefault(pid, []).append(pts if white == name else 1 - pts)
    return [sum(p) / 2 for p in pairs.values() if len(p) == 2]


def llr(scores: list[float], elo0: float, elo1: float) -> float:
    n = len(scores)
    if n < 2:
        return 0.0
    s0, s1 = expected(elo0), expected(elo1)
    mean = sum(scores) / n
    # Half a pair of prior spread keeps a run of equal scores from looking certain.
    var = (sum((s - mean) ** 2 for s in scores) + 0.5 * 0.125) / n
    return n * (s1 - s0) * (2 * mean - s0 - s1) / (2 * var)


def verdict(scores: list[float], elo0: float, elo1: float, alpha: float = 0.05, beta: float = 0.05) -> dict:
    value = llr(scores, elo0, elo1)
    upper, lower = math.log((1 - beta) / alpha), math.log(beta / (1 - alpha))
    mean = sum(scores) / max(1, len(scores))
    return {"llr": round(value, 3), "bounds": [round(lower, 3), round(upper, 3)], "pairs": len(scores),
            "score": round(mean, 4), "decision": "elo1" if value >= upper else "elo0" if value <= lower else None}


def test(run: str, a: dict, b: dict, elo0: float, elo1: float, play, max_pairs: int = 5000,
         pairs_per_chunk: int = 12, chunks: int = 8, seed: int = 1) -> dict:
    """Play rounds of chunks until the test decides; `play` as in hce.rate.rate_many."""
    fields = {"run": run, "a": a, "b": b, "pairs": pairs_per_chunk, "pairs_per_chunk": pairs_per_chunk, "seed": seed}
    folder = MatchSpec(**fields).dir
    while True:
        # Chunks are judged in order, so the verdict does not depend on how many ran at once.
        done, scores = 0, []
        while (f := folder / f"chunk_{done:04d}.pgn").exists():
            scores += pair_scores([f], players.name(a))
            done += 1
            v = verdict(scores, elo0, elo1)
            if v["decision"] or len(scores) >= max_pairs:
                return {"match": folder.name, "elo0": elo0, "elo1": elo1, **v}
        play([(fields | {"pairs": (i + 1) * pairs_per_chunk}, i) for i in range(done, done + chunks)])
