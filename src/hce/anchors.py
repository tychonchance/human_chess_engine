"""How far apart the Stockfish anchors really are.

    python -m hce.anchors        # table from the raw games of run p1-anchors

Every rating in this project takes Stockfish's UCI_Elo levels at face value. This
module plays neighbouring levels against each other and compares the Elo gap
they show with the one on their labels.
"""

from __future__ import annotations

import re

from .config import RAW
from .ratings import fit

RUN = "p1-anchors"
PAIR = re.compile(r"sf(\d+)(?:-tc([\d.+]+))?__vs__sf(\d+)(?:-tc([\d.+]+))?$")


def gaps(run: str = RUN) -> list[dict]:
    """One row per pair played: nominal and measured gap, higher level minus lower."""
    rows = []
    for d in (RAW / run).glob("sf*__vs__sf*"):
        a, tca, b, tcb = PAIR.match(d.name).groups()
        pgns = sorted(d.glob("chunk_*.pgn"))
        if not pgns:
            continue
        low, high = d.name.split("__vs__")
        e = fit(pgns, {low: 0.0})[high]
        rows.append({"low": int(a), "high": int(b), "clock": (tca, tcb), "nominal": int(b) - int(a),
                     "measured": e["rating"], "error95": e["error95"], "games": e["games"]})
    return sorted(rows, key=lambda r: (r["clock"] != (None, None), r["low"]))


def scale(rows: list[dict] | None = None) -> list[tuple[int, float, float]]:
    """(label, measured rating, 95% margin) along the chain of depth-limited
    neighbours, with the lowest anchor kept at its label."""
    chain = [r for r in (rows or gaps()) if r["clock"] == (None, None)]
    if not chain:
        return []
    out, at, var = [(chain[0]["low"], float(chain[0]["low"]), 0.0)], float(chain[0]["low"]), 0.0
    for r in chain:
        if r["low"] != out[-1][0]:
            continue
        at, var = at + r["measured"], var + r["error95"] ** 2
        out.append((r["high"], at, var ** 0.5))
    return out


def main() -> None:
    print("| Anchors | On the label | Measured | Games |\n| --- | --- | --- | --- |")
    for r in gaps():
        c = "" if r["clock"] == (None, None) else f" (clock: {' vs '.join(t or 'fixed depth' for t in r['clock'])})"
        print(f"| {r['low']} vs {r['high']}{c} | {r['nominal']} | {r['measured']:.0f} ± {r['error95']:.0f} | {r['games']} |")
    print("\n| Label | Measured, counting up from the lowest |\n| --- | --- |")
    for label, at, margin in scale():
        print(f"| {label} | {at:.0f} ± {margin:.0f} |")


if __name__ == "__main__":
    main()
