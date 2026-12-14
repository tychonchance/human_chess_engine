"""Write an evaluator and Max Calculation out as a manual a person can follow.

    python -m hce.manual weights/tapered-p1.json results/manual.md [settle]

hce.interpret reads the manual back, without this package's evaluators, to prove
that the text alone reproduces the engine's score. It covers piece
values, tapered tables and the linear designs. Networks follow in Phase 3.
"""

from __future__ import annotations

import sys
from pathlib import Path

from . import features
from .captures import LONGEST
from .config import ROOT, costs_cfg
from .evaluators import NAMES, PIECES, Evaluator, make_evaluator
from .io import atomic_write_text
from .linear import HEADS
from .meter import meter, pattern_table
from .timing import calc_cfg

FILES = ("a/h", "b/g", "c/f", "d/e")


def _table(title: str, rows: list[list[int]]) -> str:
    """Ranks from the far side of the board down to the player's own."""
    head = f"### {title}\n\n| Rank | {' | '.join(FILES)} |\n| --- | {' | '.join(['---'] * 4)} |\n"
    return head + "".join(f"| {r + 1} | {' | '.join(str(v) for v in rows[r])} |\n" for r in range(7, -1, -1))


# The feature groups in words. hce.interpret implements these words, not the code.
GROUP_TEXT = {
    "mobility": """Count the squares each knight, bishop, rook and queen can move to, whether empty or holding an enemy piece, ignoring pins and checks. Leave out squares that an enemy pawn attacks. Look up the count in the piece's row of the table.""",
    "pawns": """Ranks are counted from the pawn's own side.

- **Passed:** no enemy pawn is ahead of it on its own file or on a file beside it.
- **Connected:** a pawn of its own side stands right beside it or protects it.
- **Isolated:** its side has no pawn on the files beside it.
- **Doubled:** a pawn of its own side is ahead of it on the same file.
- **Backward:** not isolated, no pawn of its own side on the files beside it is level with it or behind it, and an enemy pawn attacks the square in front of it.

Several of these can apply to one pawn.""",
    "king": """Look at the king's file and the files beside it.

- **Shield pawns:** your own pawns on these files, one or two ranks ahead of your king. Three or more score nothing.
- **Open file:** each of these files with no pawns at all.
- **Half-open file:** each of these files with enemy pawns but none of yours.
- **Near and far storm pawns:** enemy pawns on these files, one or two ranks ahead of your king (near), or three or four (far).
- **Attackers:** how many enemy knights, bishops, rooks and queens attack your king's square or a square next to it.""",
    "threats": """A piece is in danger if a cheaper enemy piece attacks it, or if any enemy piece attacks it and nothing protects it. Knights and bishops are worth the same here, and an enemy king counts as an attacker only of unprotected pieces. Use the first five rows for the side to move and the last five for the side that is waiting.""",
    "specifics": """- **Bishop pair:** your side has two or more bishops.
- **Rook on open file:** no pawns on its file. **Half-open file:** enemy pawns but none of yours.
- **Rook on rank 7:** counted from its own side.
- **Knight outpost:** a knight on its rank 4, 5 or 6, protected by a pawn, with no enemy pawn on the files beside it that is further ahead.
- **Pawn on own bishop's colour:** for each of your bishops, count your pawns on squares of its colour.
- **Minor piece guarded by pawn:** each knight or bishop that one of your pawns protects.""",
    "tempo": "Counted for the side to move.",
}


def _linear_section(d: dict) -> str:
    names = HEADS[d["blend"]]
    split, taper, grain = d["squares"] == "rank and file", d["blend"] == "taper", d["grain"]
    where = ("by its type, its rank and its file: add the three numbers" if split else "by its rank and file")
    text = f"""## Scoring rule

Look up each piece {where}. Count ranks from the piece's own side of the board, so a black pawn on its starting square is on rank 2. Files are mirrored: a and h share a column.

Phase: count 1 for each knight and bishop, 2 for each rook and 4 for each queen, both sides together. If the count passes 24, use 24.

"""
    if taper:
        text += """Keep two totals, one with the middlegame numbers and one with the endgame numbers. In each, add White's numbers and subtract Black's. Score = middlegame total × phase + endgame total × (24 − phase).

"""
    else:
        text += """Use one set of numbers: **opening** if the phase is 17 or more, **middlegame** if it is 9 to 16, and **endgame** if it is 8 or less. Add White's numbers and subtract Black's. The result is the score.

"""
    text += f"""A higher score is better for White. One point is {f"{grain}/24 of a" if taper and grain > 1 else "1/24 of a" if taper else grain if grain > 1 else "one"} centipawn{"" if taper or grain == 1 else "s"}.

**When comparing moves,** take the phase from the position on the board and keep it for every line. Then work out only what each line changes: anything that the final position shares with the position on the board cancels.

"""
    pieces = [NAMES[p] for p in PIECES]
    if split:
        rows = "".join(f"| {p} | {' | '.join(str(h['squares']['piece'][i]) for h in d['heads'])} |\n" for i, p in enumerate(pieces))
        text += f"### Piece values\n\n| Piece | {' | '.join(names)} |\n| --- |{' --- |' * len(names)}\n{rows}\n"
        for n, h in zip(names, d["heads"]):
            rows = "".join(f"| {r + 1} | {' | '.join(str(h['squares']['rank'][i][r]) for i in range(6))} |\n" for r in range(8))
            text += f"### Rank values, {n}\n\n| Rank | {' | '.join(pieces)} |\n| --- |{' --- |' * 6}\n{rows}\n"
            rows = "".join(f"| {FILES[f]} | {' | '.join(str(h['squares']['file'][i][f]) for i in range(6))} |\n" for f in range(4))
            text += f"### File values, {n}\n\n| File | {' | '.join(pieces)} |\n| --- |{' --- |' * 6}\n{rows}\n"
    else:
        for n, h in zip(names, d["heads"]):
            for i, p in enumerate(pieces):
                t = h["squares"]["table"][i]
                text += _table(f"{p.capitalize()}, {n}", [t[r * 4:r * 4 + 4] for r in range(8)]) + "\n"
    for g in d["groups"]:
        rows = "".join(f"| {x} | {' | '.join(str(h['features'][g][i]) for h in d['heads'])} |\n"
                       for i, x in enumerate(features.GROUPS[g]))
        text += (f"### {g.capitalize()}\n\n{GROUP_TEXT[g]}\n\n| Feature | {' | '.join(names)} |\n"
                 f"| --- |{' --- |' * len(names)}\n{rows}\n")
    return text


def evaluator_section(ev: Evaluator) -> str:
    d = ev.export()
    if d["kind"] == "linear":
        return _linear_section(d)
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


ENDS = {
    "recaptures": "At the end of each line, if the last move was a capture, follow the recaptures on that square, always with "
                  "the least valuable piece. Either side may stop when recapturing would make things worse for them.",
    "settle": "At the end of each line, settle the captures. For each enemy piece that the side to move attacks, count out the "
              "captures on its square: both sides take with their cheapest piece (of two alike, the one on the lower rank, then the one further left, seen from White's side) and may stop when going on would lose material "
              "(pawn 1, knight 3, bishop 3, rook 5, queen 9; ignore moves that a pin forbids). Play the first capture of the "
              "exchange that wins the most. If two win the same, take the more valuable piece, and if they are still equal, the "
              "piece on the lower rank, then the one further left. Then do the same for the other "
              f"side, and go on until the side to move wins nothing, or {LONGEST} captures have been played. Promoting captures make a "
              "queen. Do not capture en passant. Score only the quiet position you reach.",
}


def procedure_section(ev: Evaluator, captures: str = "recaptures") -> str:
    p = calc_cfg()["patterns"]
    sizes = "\n".join(f"- **{n.capitalize()}:** {' × '.join(map(str, w))}" for n, w in p.items())
    return f"""## Max Calculation

1. List your candidate moves, likeliest first. Note the move you would play by feel.
2. Choose a pattern size for the time you can spend.
3. Start with your move by feel, then take the others in order. For each candidate, imagine it played and list the opponent's likeliest replies. In the large pattern, list your own likeliest answers to each reply as well.
4. {ENDS[captures]}
5. Score the final position, updating the totals move by move along the line.
6. A candidate is worth the score after the opponent's best reply. In the large pattern, take your best answer first. As soon as one reply makes a candidate no better than the best candidate so far, drop it and move on.
7. Play the candidate with the best score. If it does not beat your move by feel by more than the margin, play your move by feel.

Pattern sizes (candidates × replies × answers):

{sizes}
"""


def write(ev: Evaluator, captures: str = "recaptures") -> str:
    m = meter(ev)
    s = costs_cfg()["seconds"]
    return (f"# Manual: {ev.name}\n\n" + evaluator_section(ev) + "\n" + procedure_section(ev, captures)
            + f"\n## What it costs\n\nMemorise {m['values']} values ({m['digits']} digits). Times assume "
            f"{s['add_subtract']:g} s per sum and {s['recall_value']:g} s to recall a value.\n\n" + pattern_table(ev) + "\n")


if __name__ == "__main__":
    out = Path(sys.argv[2])
    out.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_text(out, write(make_evaluator(str(Path(sys.argv[1]).resolve().relative_to(ROOT)) if "/" in sys.argv[1] else sys.argv[1]), *sys.argv[3:]))
    print(f"wrote {out}")
