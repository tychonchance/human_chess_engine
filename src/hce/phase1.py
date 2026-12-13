"""Every Phase 1 table, regenerated from raw logs.

    python -m hce.phase1         # needs `hce.cloud pull` of the runs below first
"""

from __future__ import annotations

import json

from . import anchors, players
from .config import RAW, ROOT
from .evaluators import make_evaluator
from .io import read_jsonl
from .meter import logged, meter, pattern_table
from .rate import current
from .ratings import fit

GAUNTLET = "p1-gauntlet"
WEIGHTS = "weights/tapered-p1.json"


def ceiling() -> None:
    p = players.hybrid(elo=1500, k=3, trigger="every")
    a, b = current("phase0", p), current("p1-ceiling-2", p)
    if b:
        print("| Run | Rating | Games |\n| --- | --- | --- |")
        for n, e in (("Phase 0, on the Mac", a), ("Phase 1, on Modal", b)):
            print(f"| {n} | {e['rating']:.0f} ± {e['error95']:.0f} | {e['games']} |")


def rescaled() -> None:
    """Phase 0's ratings on the measured scale."""
    new = anchors.measured_scale()
    pgns = sorted((RAW / "phase0").glob("*__vs__sf*/chunk_*.pgn"))
    old = fit(pgns)
    print("| Player | Rating by labels | Gain | Rating by measured spacing | Gain |\n| --- | --- | --- | --- | --- |")
    for n in sorted(x for x in old if x.startswith(("maia", "hyb"))):
        base = n.split("-")[1] if n.startswith("hyb") else n
        gain = [f"+{s[n]['rating'] - s[base]['rating']:.0f}" if n != base else "" for s in (old, new)]
        print(f"| {n} | {old[n]['rating']:.0f} | {gain[0]} | {new[n]['rating']:.0f} | {gain[1]} |")


def ladder() -> None:
    new = anchors.measured_scale()
    print("| Nodes per move | Rating by labels | Rating by measured spacing | Games |\n| --- | --- | --- | --- |")
    for d in sorted({int(f.name.split("__")[0][3:]) for f in (RAW / "p1-ladder").glob("sfn*__vs__*")}):
        e = current("p1-ladder", players.stockfish_nodes(d))
        print(f"| {d:,} | {e['rating']:.0f} ± {e['error95']:.0f} | {new[f'sfn{d}']['rating']:.0f} | {e['games']} |")


def data() -> None:
    f = ROOT / "data/phase1/manifest.json"
    if f.exists():
        m = json.loads(f.read_text())
        m.pop("files")
        m.pop("config")
        print(json.dumps(m, indent=1))


def evaluators() -> None:
    print("| Evaluator | Values to memorise | Digits | Running totals | Minutes per full evaluation |"
          "\n| --- | --- | --- | --- | --- |")
    for spec in ("material", WEIGHTS):
        if spec == WEIGHTS and not (ROOT / WEIGHTS).exists():
            continue
        m = meter(make_evaluator(spec))
        print(f"| {m['name']} | {m['values']} | {m['digits']} | {m['numbers_held']} | {m['seconds_per_evaluation'] / 60:.1f} |")
    if (ROOT / WEIGHTS).exists():
        print("\n" + pattern_table(make_evaluator(WEIGHTS)))
        print(json.dumps(json.loads((ROOT / WEIGHTS).read_text())["report"]["integer"]))


def gauntlet() -> None:
    rows = logged(GAUNTLET)
    if not rows:
        return
    new = anchors.measured_scale(anchors.RUNS + (GAUNTLET,))
    for r in rows:
        pgns = sorted((RAW / GAUNTLET).glob(f"{r['player']}__vs__*/chunk_*.pgn"))
        e = fit(pgns)[r["player"]]
        chunks = [c for c in read_jsonl(RAW / GAUNTLET / "ledger.jsonl") if c["pair"].startswith(r["player"] + "__")]
        print(f"{r['player']}: {e['rating']:.0f} ± {e['error95']:.0f} by labels, {new[r['player']]['rating']:.0f} by "
              f"measured spacing, {e['games']} games, ${sum(c.get('usd', 0) for c in chunks):.2f}")
        print({k: round(v, 2) if isinstance(v, float) else v for k, v in r.items()})


def main() -> None:
    for title, f in (("Anchor spacing", anchors.main), ("Ceiling: perfect judge, 1500, top 3", ceiling),
                     ("Phase 0 on the measured spacing", rescaled), ("Fixed-node ladder", ladder),
                     ("Data", data), ("Evaluators", evaluators), ("Gauntlet", gauntlet)):
        print(f"\n## {title}\n")
        f()


if __name__ == "__main__":
    main()
