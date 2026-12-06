"""Rate one player against the Stockfish anchor ladder until the interval is tight.

Each step plays one chunk against the anchor nearest the current estimate (the
most informative opponent), then re-rates with Ordo from every PGN of that
player in the run. Stops when the 95% margin is within `target`. Resumable:
finished chunks are reused.
"""

from __future__ import annotations

import json
import math

from . import players
from .config import RAW
from .matches import MatchSpec, run_match
from .ratings import ordo

LOW, HIGH = 1320, 3190


def nearest_anchor(estimate: float, step: int = 50) -> int:
    return int(min(HIGH, max(LOW, step * round(estimate / step))))


def current(run: str, player: dict) -> dict | None:
    name = players.name(player)
    pgns = sorted((RAW / run).glob(f"{name}__vs__*/chunk_*.pgn"))
    if not pgns:
        return None
    for r in ordo(pgns, simulations=1000):
        if r["PLAYER"] == name:
            err = float(r["ERROR"]) if r["ERROR"] not in ("-", "") else math.inf
            return {"player": name, "rating": float(r["RATING"]), "error95": err,
                    "games": int(r["PLAYED"]), "score": float(r["(%)"]) / 100}
    return None


def rate(run: str, player: dict, guess: float, target: float, max_games: int = 3000,
         pairs_per_chunk: int = 12, concurrency: int = 6, seed: int = 1) -> dict:
    while True:
        est = current(run, player)
        if est and est["error95"] <= target and est["games"] >= 100:
            break
        if est and est["games"] >= max_games:
            est["stopped"] = "max_games"
            break
        anchor = nearest_anchor(est["rating"] if est else guess)
        opp = players.stockfish_elo(anchor)
        m = MatchSpec(run=run, a=player, b=opp, pairs=pairs_per_chunk,
                      pairs_per_chunk=pairs_per_chunk, concurrency=concurrency, seed=seed)
        # One more chunk against this anchor than already exists.
        existing = len(list(m.dir.glob("chunk_*.pgn")))
        m.pairs = (existing + 1) * pairs_per_chunk
        run_match(m)
        if est:
            print(f"{est['player']}: {est['rating']:.0f} ± {est['error95']:.0f} after {est['games']} games",
                  flush=True)
    with (RAW / run / "ratings.jsonl").open("a") as f:
        f.write(json.dumps(est) + "\n")
    print(f"DONE {est}", flush=True)
    return est
