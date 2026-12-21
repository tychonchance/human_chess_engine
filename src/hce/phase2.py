"""Every Phase 2 match table, regenerated from raw logs and the jobs files.

    python -m hce.phase2         # needs `hce.cloud pull` of the runs below first

Training and offline results come from `python -m hce.train linear` and
`python -m hce.study`; docs/phase2-results.md gives the commands.
"""

from __future__ import annotations

import json

from . import players
from .config import RAW, ROOT
from .matches import MatchSpec
from .meter import logged
from .rate import current
from .sprt import pair_scores, verdict

RATED = ("p2-explore-2", "p2-explore-3", "p2-explore-4", "p2-explore-5", "p2-frontier", "p2-frontier-long", "p2-time", "p2-few-deep", "p2-costs")
TESTED = ("p2-sprt", "p2-integer")


def jobs(run: str) -> list[dict]:
    """The run's jobs, from whichever jobs file names it."""
    files = sorted((ROOT / "config/jobs").glob("p2-*.json"))
    return [j for f in files for j in json.loads(f.read_text()) if j["run"] == run]


def ratings() -> None:
    print("| Run | Player | Rating | Games | Minutes per calculation | Hours per game | Calculated moves per game |"
          "\n| --- | --- | --- | --- | --- | --- | --- |")
    for run in RATED:
        costs = {r["player"]: r for r in logged(run)}
        for j in jobs(run):
            e, c = current(run, j["player"]), costs.get(players.name(j["player"]))
            if e and c:
                name = players.name(j["player"]).removeprefix("hyb-maia1500-k3-")
                print(f"| {run} | {name} | {e['rating']:.0f} ± {e['error95']:.0f} | {e['games']} | "
                      f"{c['minutes_per_calculation']:.1f} | {c['hours_per_game']:.1f} | {c['calculated_per_game']:.1f} |")


def tests() -> None:
    print("| Run | Player | Against | Share of points | Pairs | Tested gains | Verdict |\n| --- | --- | --- | --- | --- | --- | --- |")
    for run in TESTED:
        for j in jobs(run):
            m = MatchSpec(run, j["a"], j["b"], 1)
            scores, i = [], 0
            while (f := m.dir / f"chunk_{i:04d}.pgn").exists():  # as hce.sprt judges them, in order
                scores += pair_scores([f], players.name(j["a"]))
                i += 1
                v = verdict(scores, j["elo0"], j["elo1"])
                if v["decision"]:
                    break
            if scores:
                print(f"| {run} | {players.name(j['a'])} | {players.name(j['b'])} | {100 * v['score']:.1f}% | {v['pairs']} | "
                      f"{j['elo0']} or {j['elo1']} | {j[v['decision']] if v['decision'] else 'undecided'} |")


def spent() -> None:
    total = 0.0
    for f in sorted(RAW.glob("p2-*/ledger.jsonl")):
        rows = [json.loads(x) for x in f.read_text().splitlines()]
        usd = sum(r.get("usd", 0) for r in rows)
        total += usd
        print(f"- {f.parent.name}: {sum(r['games'] for r in rows)} games, ${usd:.2f}")
    print(f"- all: ${total:.2f} at list prices")


def main() -> None:
    for title, f in (("Ratings", ratings), ("Direct matches", tests), ("Cost on Modal", spent)):
        print(f"\n## {title}\n")
        f()


if __name__ == "__main__":
    main()
