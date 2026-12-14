"""Acceptance check: the same seed and budget give identical moves and costs.

Compares two runs of the same match, chunk by chunk:

    python tests/repeat_check.py p1-repeat-a p1-repeat-b
"""
import collections
import sys

import chess.pgn

from hce.config import RAW
from hce.io import read_jsonl


def load(run):
    games, moves = {}, collections.Counter()
    for f in (RAW / run).glob("*/chunk_*.pgn"):
        with f.open() as h:
            while g := chess.pgn.read_game(h):
                games[f.parent.name, f.name, g.headers["Round"], g.headers["White"]] = [m.uci() for m in g.mainline_moves()]
        for log in f.with_suffix(".moves").glob("*.jsonl"):
            for r in read_jsonl(log):
                r.pop("secs")
                moves[f.parent.name, str(sorted(r.items()))] += 1
    return games, moves


(ga, ma), (gb, mb) = load(sys.argv[1]), load(sys.argv[2])
assert ga and ga.keys() == gb.keys(), "the runs hold different games"
print(f"games: {sum(ga[k] == gb[k] for k in ga)} of {len(ga)} identical")
print(f"hybrid player's moves: {sum((ma & mb).values())} of {sum(ma.values())} identical in every logged field, cost included")
sys.exit(not (ga == gb and ma == mb))
