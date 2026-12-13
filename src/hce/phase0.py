"""Phase 0 rating jobs: the intuition model alone, then the perfect-judge ceilings.

    python -m hce.phase0 run        # play everything not yet finished (resumable)
    python -m hce.phase0 report     # ratings table from the raw PGNs
    python -m hce.phase0 turing     # Turing's paper machine as a historical anchor

All games live under results/raw/phase0/. Run overnight under caffeinate.
"""

from __future__ import annotations

import sys

from . import players
from .config import RAW
from .io import read_jsonl
from .rate import current, rate

RUN = "phase0"
ELOS = (1500, 2200, 2600)
# The oracle's threshold is in expected score (0-1). The policy trigger fires when
# the intuition model's top move has probability below POLICY_T; 0.63 makes it
# fire on 60% of moves at 1500 (Deutsch's 24 of 40), measured on 300 Lichess
# positions per rating outside the recall set (2200: 51%, 2600: 52%).
ORACLE_T = 0.02
POLICY_T = 0.63

GUESS_ALONE = {1500: 1450, 2200: 2000, 2600: 2300}
GUESS_CEIL = {1500: 2300, 2200: 2800, 2600: 3000}


def jobs() -> list[tuple[dict, float, float]]:
    """(player, starting guess, target 95% margin), in priority order."""
    out = [(players.maia(e), GUESS_ALONE[e], 20) for e in ELOS]
    for k in (3, 2):
        out += [(players.hybrid(elo=e, k=k, trigger="every"), GUESS_CEIL[e], 30) for e in ELOS]
    for k in (3, 2):
        out += [(players.hybrid(elo=e, k=k, trigger="every", forcing=True), GUESS_CEIL[e], 30) for e in ELOS]
    for e in ELOS:
        out += [
            (players.hybrid(elo=e, k=3, trigger="oracle", threshold=ORACLE_T), GUESS_CEIL[e], 30),
            (players.hybrid(elo=e, k=3, trigger="rule"), GUESS_CEIL[e], 30),
            (players.hybrid(elo=e, k=3, trigger="policy", threshold=POLICY_T), GUESS_CEIL[e], 30),
        ]
    return out


def move_stats(name: str) -> dict:
    """Share of moves judged critical, and of moves the judge changed, from move logs."""
    n = crit = changed = 0
    # chunk_*.moves/ holds committed chunks only; top-level moves_*.jsonl are from
    # runs before that layout and may include games of chunks later replayed.
    files = list((RAW / RUN).glob(f"{name}__vs__*/chunk_*.moves/moves_*.jsonl")) \
        + list((RAW / RUN).glob(f"{name}__vs__*/moves_*.jsonl"))
    for f in files:
        for r in read_jsonl(f):
            n += 1
            crit += r["critical"]
            changed += r["changed"]
    return {"moves": n, "critical": crit / n if n else None, "changed": changed / n if n else None}


def report() -> None:
    rows = []
    for p, _, target in jobs():
        est = current(RUN, p, labels=True)  # as published; hce.phase1 gives both scales
        if not est:
            continue
        row = {**est, "target": target}
        if p["kind"] == "hybrid":
            row.update(move_stats(players.name(p)))
        rows.append(row)
    base = {r["player"]: r["rating"] for r in rows if r["player"].startswith("maia")}
    print(f"{'player':42} {'rating':>7} {'±95%':>5} {'games':>6} {'gain':>6} {'crit%':>6} {'chg%':>5}")
    for r in rows:
        gain = ""
        if r["player"].startswith("hyb-"):
            b = base.get(r["player"].split("-")[1])
            gain = f"{r['rating'] - b:+.0f}" if b else ""
        crit = f"{100 * r['critical']:.0f}" if r.get("critical") is not None else ""
        chg = f"{100 * r['changed']:.0f}" if r.get("changed") is not None else ""
        print(f"{r['player']:42} {r['rating']:7.0f} {r['error95']:5.0f} {r['games']:6d} {gain:>6} {crit:>6} {chg:>5}")


def turing(pairs: int = 50, concurrency: int = 2) -> None:
    """Step 6: Turing's paper machine, rated through Maia-3 at 1100 as a bridge,
    because it is likely below Stockfish's lowest anchor (1320)."""
    from .matches import MatchSpec, run_match
    from .ratings import fit

    t, m1100, sf = players.turing(), players.maia(1100), players.stockfish_elo(1320)
    pgns = []
    for a, b in ((t, sf), (t, m1100), (m1100, sf)):
        pgns += run_match(MatchSpec(run=RUN + "-turing", a=a, b=b, pairs=pairs,
                                    pairs_per_chunk=10, concurrency=concurrency))
    for r in fit(pgns).values():
        print(r)


def main() -> None:
    cmd = sys.argv[1] if len(sys.argv) > 1 else "report"
    if cmd == "run":
        for p, guess, target in jobs():
            rate(RUN, p, guess, target)
    elif cmd == "turing":
        turing()
        return
    report()


if __name__ == "__main__":
    main()
