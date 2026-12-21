"""The cost meter: what any design asks of a human, before and after playing.

    python -m hce.meter material weights/tapered-p1.json    # planned costs
    python -m hce.meter --run p1-repeat-a                   # costs logged in matches

Planned costs use a quiet move as the typical move and leave out capture
sequences; logged costs are what the ledger charged in real games.
"""

from __future__ import annotations

import sys
from collections import Counter, defaultdict

import chess

from .calc import pattern_seconds
from .config import RAW
from .cost import price
from .evaluators import Evaluator, make_evaluator
from .io import read_jsonl
from .timing import calc_cfg

SCALES = (0.5, 1.0, 1.5)  # every headline figure is also given with the constants at ±50%


def leaves(pattern) -> int:
    n = 1
    for w in pattern:
        n *= w
    return n


def meter(ev: Evaluator) -> dict:
    """Everything the plan asks the cost meter to report, for one evaluator."""
    move, full = ev.nominal_move_ops(), ev.full_ops(chess.Board())
    propose = Counter(propose_candidates=1)
    critical = calc_cfg()["time"]["expected_critical"]
    out = {"name": ev.name, **ev.memory(), "numbers_held": ev.numbers_held,
           "ops_per_evaluation": sum(full.values()), "ops_per_move_change": sum((move + ev.nominal_leaf_ops()).values()),
           "seconds_per_evaluation": price(full), "seconds_per_move_change": price(move + ev.nominal_leaf_ops())}
    out["patterns"] = {}
    for name, p in calc_cfg()["patterns"].items():
        p = tuple(p)
        minutes = [(pattern_seconds(p, ev, s) + price(propose, s)) / 60 for s in SCALES]
        out["patterns"][name] = {"shape": p, "leaves": leaves(p), "minutes": minutes,
                                 "hours_per_game": [m * critical / 60 for m in minutes]}
    return out


def pattern_table(ev: Evaluator) -> str:
    m = meter(ev)
    n = calc_cfg()["time"]["expected_critical"]
    rows = "".join(
        f"| {name} | {p['leaves']} | {p['minutes'][1]:.1f} ({p['minutes'][0]:.1f} to {p['minutes'][2]:.1f}) | "
        f"{p['hours_per_game'][1]:.1f} ({p['hours_per_game'][0]:.1f} to {p['hours_per_game'][2]:.1f}) |\n"
        for name, p in m["patterns"].items())
    return (f"| Pattern | Positions scored | Minutes per critical move (constants −50% to +50%) | "
            f"Hours per game at {n} critical moves |\n| --- | --- | --- | --- |\n" + rows)


def logged(run: str) -> list[dict]:
    """Costs charged in a run's games, by player."""
    rows = defaultdict(list)
    games = defaultdict(int)
    for f in (RAW / run).glob("*/chunk_*.moves/moves_*.jsonl"):
        name, last = f.parent.parent.name.split("__vs__")[0], 10**9
        for r in read_jsonl(f):
            games[name] += r["ply"] < last
            last = r["ply"]
            rows[name].append(r)
    out = []
    for name, rs in sorted(rows.items()):
        calc = [r for r in rs if r.get("calc_seconds")]
        n = games[name]
        out.append({"player": name, "games": n, "moves_per_game": len(rs) / n,
                    "critical_per_game": sum(r["critical"] for r in rs) / n, "calculated_per_game": len(calc) / n,
                    "minutes_per_calculation": sum(r["calc_seconds"] for r in calc) / 60 / max(1, len(calc)),
                    "longest_minutes": max((r["calc_seconds"] for r in calc), default=0) / 60,
                    "hours_per_game": sum(r["calc_seconds"] for r in calc) / 3600 / n,
                    "leaves": sum(r["leaves"] for r in calc) / max(1, len(calc)),
                    "changed_per_game": sum(r["changed"] for r in rs) / n,
                    "max_numbers_held": max((r["max_held"] for r in calc), default=0),
                    "max_plies_visualised": max((r["max_visualised"] for r in calc), default=0)})
    return out


def main() -> None:
    if sys.argv[1] == "--run":
        for r in logged(sys.argv[2]):
            print({k: round(v, 2) if isinstance(v, float) else v for k, v in r.items()})
        return
    for spec in sys.argv[1:]:
        ev = make_evaluator(spec)
        m = meter(ev)
        print(f"\n{m['name']}: {m['parameters']} parameters; {m['values']} values and {m['digits']} digits to memorise "
              f"in {m['tables']} tables; {m['numbers_held']} running totals\n"
              f"full evaluation {m['ops_per_evaluation']} steps, {m['seconds_per_evaluation'] / 60:.1f} min; "
              f"one move's change and score {m['ops_per_move_change']} steps, {m['seconds_per_move_change']:.0f} s\n")
        print(pattern_table(ev))


if __name__ == "__main__":
    main()
