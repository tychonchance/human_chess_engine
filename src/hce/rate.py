"""Rate one player against the Stockfish anchor ladder until the interval is tight.

Each step plays one chunk against the anchor nearest the current estimate (the
most informative opponent), then re-rates (hce.ratings.fit) from every PGN of that
player in the run. Stops when the 95% margin is within `target`. Resumable:
finished chunks are reused.
"""

from __future__ import annotations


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
    # Idempotent: re-running a finished job does not add a second row.
    done = [r for r in read_jsonl(RAW / run / "ratings.jsonl") if r.get("player") == est["player"]]
    if not done or done[-1].get("games") != est["games"]:
        append_jsonl(RAW / run / "ratings.jsonl", est)
    print(f"DONE {est}", flush=True)
    return est
