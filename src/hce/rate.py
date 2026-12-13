"""Rate one player against the Stockfish anchor ladder until the interval is tight.

Each step plays one chunk against the anchor nearest the current estimate (the
most informative opponent), then re-rates (hce.ratings.fit) from every PGN of that
player in the run. Stops when the 95% margin is within `target`. Resumable:
finished chunks are reused.
"""

from __future__ import annotations

import math

from . import players
from .config import RAW
from .matches import MatchSpec, run_match
from .io import append_jsonl, read_jsonl
from .ratings import fit

LOW, HIGH = 1320, 3190


def nearest_anchor(estimate: float, step: int = 50) -> int:
    return int(min(HIGH, max(LOW, step * round(estimate / step))))


def current(run: str, player: dict) -> dict | None:
    name = players.name(player)
    pgns = sorted((RAW / run).glob(f"{name}__vs__*/chunk_*.pgn"))
    if not pgns:
        return None
    est = fit(pgns)[name]
    return {k: est[k] for k in ("player", "rating", "error95", "games", "score")}


def record(run: str, est: dict) -> None:
    # Idempotent: re-running a finished job does not add a second row.
    done = [r for r in read_jsonl(RAW / run / "ratings.jsonl") if r.get("player") == est["player"]]
    if not done or done[-1].get("games") != est["games"]:
        append_jsonl(RAW / run / "ratings.jsonl", est)
    print(f"DONE {est}", flush=True)


def rate_many(run: str, player: dict, guess: float, target: float, play, max_games: int = 3000,
              pairs_per_chunk: int = 12, chunks: int = 4, seed: int = 1) -> dict:
    """`rate`, but `chunks` chunks at a time: `play` takes a list of (MatchSpec
    fields, chunk index) and returns when they are all finished. The first round
    plays one chunk against each of up to four anchors around the guess."""
    while True:
        est = current(run, player)
        if est and est["error95"] <= target and est["games"] >= 100:
            break
        if est and est["games"] >= max_games:
            est["stopped"] = "max_games"
            break
        if est and math.isfinite(est["error95"]):
            centre = est["rating"]
            # The margin shrinks with the square root of the games played.
            need = est["games"] * ((est["error95"] / target) ** 2 - 1) / (2 * pairs_per_chunk)
            # At most double the games each round, so that an early, rough estimate
            # does not settle which anchor most of the games are played against.
            n = min(chunks, max(1, math.ceil(need)), max(1, est["games"] // (2 * pairs_per_chunk)))
            anchors = [nearest_anchor(centre)] * n
        else:
            centre = est["rating"] if est else guess
            first = min(chunks, 4)
            anchors = [nearest_anchor(centre + 200 * (j - (first - 1) / 2)) for j in range(first)]
        tasks, taken = [], {}
        for a in anchors:
            fields = {"run": run, "a": player, "b": players.stockfish_elo(a), "pairs": pairs_per_chunk,
                      "pairs_per_chunk": pairs_per_chunk, "seed": seed}
            first = len(list(MatchSpec(**fields).dir.glob("chunk_*.pgn")))
            i = taken.get(a, first)
            taken[a] = i + 1
            tasks.append((fields | {"pairs": (i + 1) * pairs_per_chunk}, i))
        play(tasks)
        est = current(run, player)
        print(f"{est['player']}: {est['rating']:.0f} ± {est['error95']:.0f} after {est['games']} games", flush=True)
    record(run, est)
    return est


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
    record(run, est)
    return est
