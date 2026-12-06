"""Ratings from raw PGNs with Ordo, anchored to Stockfish's UCI_Elo levels.

Every Stockfish anchor `sf<elo>` is fixed at its nominal UCI_Elo, which defines
the rating scale (Stockfish calibrates UCI_Elo to CCRL). Errors are Ordo's 95%
margins from simulation.
"""

from __future__ import annotations

import csv
import re
import subprocess
import tempfile
from pathlib import Path

from .config import path

ANCHOR = re.compile(r"^sf(\d+)$")


def score_table(pgns: list[Path]) -> dict[tuple[str, str], list[float]]:
    """(white, black) -> [white points, games]. Cheap summary without Ordo."""
    table: dict[tuple[str, str], list[float]] = {}
    for p in pgns:
        white = black = None
        for line in p.read_text().splitlines():
            if line.startswith("[White "):
                white = line.split('"')[1]
            elif line.startswith("[Black "):
                black = line.split('"')[1]
            elif line.startswith("[Result "):
                res = line.split('"')[1]
                pts = {"1-0": 1.0, "0-1": 0.0, "1/2-1/2": 0.5}.get(res)
                if pts is not None:
                    t = table.setdefault((white, black), [0.0, 0])
                    t[0] += pts
                    t[1] += 1
    return table


def ordo(pgns: list[Path], simulations: int = 1000, extra_anchors: dict[str, float] | None = None) -> list[dict]:
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        combined = tmp / "all.pgn"
        with combined.open("w") as f:
            for p in pgns:
                f.write(p.read_text().rstrip() + "\n\n")
        names = {k[0] for k in score_table(pgns)} | {k[1] for k in score_table(pgns)}
        anchors = {n: float(ANCHOR.match(n).group(1)) for n in names if ANCHOR.match(n)}
        anchors.update(extra_anchors or {})
        if not anchors:
            raise ValueError("no anchors among players")
        if len(anchors) == 1:
            (name, rating), = anchors.items()
            anchor_args = ["-a", str(rating), "-A", name]
        else:
            (tmp / "anchors.csv").write_text("".join(f'"{n}",{r}\n' for n, r in anchors.items()))
            anchor_args = ["-m", str(tmp / "anchors.csv")]
        out = tmp / "ratings.csv"
        # Games come in colour-reversed pairs, so White's advantage is fixed at 0
        # rather than fitted; fitting it is unstable on small samples.
        subprocess.run([str(path("ordo")), "-p", str(combined), *anchor_args, "-w", "0", "-D",
                        "-s", str(simulations), "-c", str(out)],
                       check=True, capture_output=True, text=True)
        rows = []
        with out.open() as f:
            for r in csv.DictReader(f, skipinitialspace=True):
                r = {k.strip().strip('"'): v.strip().strip('"') for k, v in r.items()}
                rows.append(r)
        return rows
