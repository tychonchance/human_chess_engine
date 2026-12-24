"""What thinking longer adds, by player and kind of moment, from the raw match logs.

    python -m hce.gains        # reads results/raw/longer; a minute or two

The gain is over the same player without the extra thinking, on the current scale.
"""

from __future__ import annotations

import glob
import json

from . import players
from .config import ROOT
from .rate import current

RUN, RAW = "longer", ROOT / "results/raw"
JOBS = ROOT / "config/jobs/longer.json"


def warnings(name: str) -> str:
    """Warnings a game, from the move logs (one file for each game's player)."""
    games = glob.glob(f"{RAW}/{RUN}/{name}__vs__*/chunk_*.moves/*.jsonl")
    fired = sum(json.loads(line)["critical"] for g in games for line in open(g) if line.endswith("}\n"))
    return f"{fired / len(games):.1f}" if games else ""


def main() -> None:
    alone = {}
    print("player | extra thinking | rating | gain | warnings a game | games")
    for job in json.loads(JOBS.read_text()):
        p = job["player"]
        if p["kind"] != "hybrid" or not (got := current(RUN, p)):
            continue
        base = players.stockfish_nodes(p["nodes"]) if p.get("nodes") else players.maia(p["elo"])
        who = players.name(base)
        alone[who] = alone.get(who) or current(RUN if p.get("nodes") else "phase0", base)
        if not alone[who]:
            continue
        a = alone[who]
        print(f"{who} ({a['rating']:.0f} ± {a['error95']:.0f}) | {p['trigger']} {p['threshold']} | {got['rating']:.0f} ± {got['error95']:.0f} | "
              f"{got['rating'] - a['rating']:+.0f} ± {(got['error95'] ** 2 + a['error95'] ** 2) ** 0.5:.0f} | {warnings(got['player'])} | {got['games']}")


if __name__ == "__main__":
    main()
