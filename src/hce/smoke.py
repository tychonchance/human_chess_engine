"""10-game smoke match: Maia-3 at 1500 against Stockfish at UCI_Elo 1320.

Checks that every pinned piece runs end to end (venv, Maia-3, Stockfish,
fastchess, Ordo) and reports the wall time against the 10-minute target.
"""

from __future__ import annotations

import shutil
import time

from . import players
from .config import RAW
from .matches import MatchSpec, run_match
from .ratings import fit, ordo_points, score_table


def main() -> None:
    shutil.rmtree(RAW / "smoke", ignore_errors=True)
    t0 = time.time()
    m = MatchSpec(run="smoke", a=players.maia(1500), b=players.stockfish_elo(1320),
                  pairs=5, pairs_per_chunk=5, concurrency=5)
    pgns = run_match(m)
    for (w, b), (pts, n) in sorted(score_table(pgns).items()):
        print(f"{w} vs {b}: {pts}/{n} for White")
    ordo = ordo_points(pgns)
    for r in fit(pgns).values():
        print(f"{r['player']}: {r['rating']:.0f} ± {r['error95']:.0f} (Ordo {ordo[r['player']]:.0f})")
    minutes = (time.time() - t0) / 60
    print(f"smoke match finished in {minutes:.1f} min ({'within' if minutes < 10 else 'OVER'} the 10-minute target)")


if __name__ == "__main__":
    main()
