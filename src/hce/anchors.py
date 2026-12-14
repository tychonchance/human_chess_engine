"""How far apart the Stockfish anchors really are.

    python -m hce.anchors           # tables from the raw games
    python -m hce.anchors freeze    # write the scale to config/anchors.toml

Stockfish's UCI_Elo labels are unevenly spaced, so ratings use the gaps measured
between neighbouring levels instead (ADR 0003). The frozen scale is what every
other module rates against; it changes only when someone freezes it again.
"""

from __future__ import annotations

import re
import sys

from .config import RAW, ROOT
from .io import atomic_write_text
from .ratings import fit

RUN = "p1-anchors"
RUNS = ("phase0", "p1-anchors", "p1-gap", "p1-ladder", "p1-ceiling-2")
CHAIN = (1320, *range(1400, 3101, 100), 3190)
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

    Only one label is kept: sf2900 stays at 2900. It is the level that matters most
    here, and the one where an anchor at fixed depth plays as well as the same
    anchor on a clock, which is how Stockfish's labels were fitted. All other Elo
    differences come from games alone. Anchors on a clock are left out: they are
    different players.
    """
    pgns = [f for r in runs for f in sorted((RAW / r).glob("*__vs__*/chunk_*.pgn")) if "-tc" not in f.parent.name]
    return fit(pgns, {"sf2900": 2900.0})


def freeze() -> None:
    est = measured_scale()
    body = "".join(f"{a} = {est[f'sf{a}']['rating']:.1f}  # ± {est[f'sf{a}']['error95']:.0f}, "
                   f"{est[f'sf{a}']['games']} games\n" for a in CHAIN)
    atomic_write_text(ROOT / "config/anchors.toml", (
        "# Measured ratings of the Stockfish anchors, by UCI_Elo label (ADR 0003).\n"
        f"# Written by `python -m hce.anchors freeze` from runs {', '.join(RUNS)}.\n"
        "# sf2900 is held at its label. Margins are 95%, relative to it.\n\n[rating]\n" + body))


def main() -> None:
    if sys.argv[1:] == ["freeze"]:
        freeze()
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
