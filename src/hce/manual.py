"""Write an evaluator and Max Calculation out as a manual a person can follow.

    python -m hce.manual weights/tapered-p1.json results/manual.md

hce.interpret reads the manual back, without this package's evaluators, to prove
that the text alone reproduces the engine's score. This is the Phase 1 skeleton:
piece values and tapered tables. Networks follow in Phase 3.
"""

from __future__ import annotations

import sys
from pathlib import Path

from .config import ROOT, costs_cfg
from .evaluators import NAMES, PIECES, Evaluator, make_evaluator
from .io import atomic_write_text
from .meter import meter, pattern_table
from .timing import calc_cfg

FILES = ("a/h", "b/g", "c/f", "d/e")


def _table(title: str, rows: list[list[int]]) -> str:
    """Ranks from the far side of the board down to the player's own."""
    head = f"### {title}\n\n| Rank | {' | '.join(FILES)} |\n| --- | {' | '.join(['---'] * 4)} |\n"
    return head + "".join(f"| {r + 1} | {' | '.join(str(v) for v in rows[r])} |\n" for r in range(7, -1, -1))


def evaluator_section(ev: Evaluator) -> str:
    d = ev.export()
    if d["kind"] == "material":
        rows = "".join(f"| {n} | {v} |\n" for n, v in d["values"].items())
        return ("## Scoring rule: piece values\n\n"
                "Add the value of each of White's pieces and subtract the value of each of Black's. "
                "Kings count nothing.\n\n### Piece values\n\n| Piece | Value |\n| --- | --- |\n" + rows)
    if d["kind"] == "tapered":
        text = """## Scoring rule: tapered tables

Each piece is worth two numbers, one for the middlegame and one for the endgame, looked up by its rank and file. Count ranks from the piece's own side of the board, so a black pawn on its starting square is on rank 2. Files are mirrored: a and h share a column.

1. Middlegame total: add the middlegame numbers of White's pieces and subtract those of Black's.
2. Endgame total: the same with the endgame numbers.
3. Phase: count 1 for each knight and bishop, 2 for each rook and 4 for each queen, both sides together. If the count passes 24, use 24.
4. Score = middlegame total × phase + endgame total × (24 − phase).

A higher score is better for White. Scores are 24 times centipawns; there is no need to divide, because you only compare them.

**After a move,** change the totals only for what moved: subtract the piece's numbers on its old square, add those on its new square, and remove a captured piece's numbers and its count from the phase. Castling moves two pieces.

"""
        for half, label in (("mg", "middlegame"), ("eg", "endgame")):
            for p in PIECES:
                t = d[half][p - 1]
                text += _table(f"{NAMES[p].capitalize()}, {label}", [t[r * 4:r * 4 + 4] for r in range(8)]) + "\n"
        return text
    raise NotImplementedError(f"no manual yet for {d['kind']} evaluators")


def procedure_section(ev: Evaluator) -> str:
    p = calc_cfg()["patterns"]
    sizes = "\n".join(f"- **{n.capitalize()}:** {' × '.join(map(str, w))}" for n, w in p.items())
    return f"""## Max Calculation

1. List your candidate moves, likeliest first. Note the move you would play by feel.
2. Choose a pattern size for the time you can spend.
3. For each candidate, imagine it played and list the opponent's likeliest replies. In the large pattern, list your own likeliest answers to each reply as well.
4. At the end of each line, if the last move was a capture, follow the recaptures on that square, always with the least valuable piece. Either side may stop when recapturing would make things worse for them.
5. Score the final position, updating the totals move by move along the line.
6. A candidate is worth the score after the opponent's best reply. In the large pattern, take your best answer first.
7. Play the candidate with the best score. If it does not beat your move by feel by more than the margin, play your move by feel.

Pattern sizes (candidates × replies × answers):

{sizes}
"""


def write(ev: Evaluator) -> str:
    m = meter(ev)
    s = costs_cfg()["seconds"]
    return (f"# Manual: {ev.name}\n\n" + evaluator_section(ev) + "\n" + procedure_section(ev)
            + f"\n## What it costs\n\nMemorise {m['values']} values ({m['digits']} digits). Times assume "
            f"{s['add_subtract']:g} s per sum and {s['recall_value']:g} s to recall a value.\n\n" + pattern_table(ev) + "\n")


if __name__ == "__main__":
    out = Path(sys.argv[2])
    out.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_text(out, write(make_evaluator(str(Path(sys.argv[1]).resolve().relative_to(ROOT)) if "/" in sys.argv[1] else sys.argv[1])))
    print(f"wrote {out}")
