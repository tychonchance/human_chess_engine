"""How far apart the Stockfish anchors really are.

    python -m hce.anchors        # tables from the raw games

Every rating in this project takes Stockfish's UCI_Elo levels at face value. This
module plays neighbouring levels against each other and compares the Elo gap
they show with the one on their labels.
"""

from __future__ import annotations

import re

from .config import RAW
from .ratings import fit

RUN = "p1-anchors"
RUNS = ("phase0", "p1-anchors", "p1-gap", "p1-ladder", "p1-ceiling-2")
CHAIN = (1320, 1500, 1700, 1900, 2100, 2300, 2500, 2700, 2900, 3100)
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


def measured_scale(runs: tuple[str, ...] = RUNS) -> dict[str, dict]:
    """Every player of these runs rated together, with the anchors' labels ignored.

    Only the average is taken from the labels: the whole scale is shifted so that
    the CHAIN anchors' ratings have the same mean as their labels. Elo differences
    then come from games alone; the absolute level is as uncertain as the labels.
    Anchors playing on a clock are left out: they are different players.
    """
    pgns = [f for r in runs for f in sorted((RAW / r).glob("*__vs__*/chunk_*.pgn")) if "-tc" not in f.parent.name]
    pin = f"sf{CHAIN[len(CHAIN) // 2]}"
    est = fit(pgns, {pin: 0.0})
    shift = sum(a - est[f"sf{a}"]["rating"] for a in CHAIN) / len(CHAIN)
    return {n: e | {"rating": e["rating"] + shift} for n, e in est.items()}


def main() -> None:
    print("| Anchors | On the label | Measured | Games |\n| --- | --- | --- | --- |")
    for r in gaps():
        c = "" if r["clock"] == (None, None) else f" ({' vs '.join(t or 'fixed depth' for t in r['clock'])})"
        print(f"| {r['low']} vs {r['high']}{c} | {r['nominal']} | {r['measured']:.0f} ± {r['error95']:.0f} | {r['games']} |")
    est = measured_scale()
    print("\n| Label | Measured rating |\n| --- | --- |")
    for a in CHAIN:
        print(f"| {a} | {est[f'sf{a}']['rating']:.0f} |")


if __name__ == "__main__":
    main()
