"""Score positions from the text of a manual alone.

Independent on purpose: it reads the manual's tables and a FEN string, and
imports nothing from this package or python-chess, so agreement with the engine
shows that the manual is complete.
"""

from __future__ import annotations

import re

PHASE = {"knight": 1, "bishop": 1, "rook": 2, "queen": 4}
LETTER = {"p": "pawn", "n": "knight", "b": "bishop", "r": "rook", "q": "queen", "k": "king"}


class Manual:
    def __init__(self, text: str):
        self.tables: dict[str, dict[str, list[int]]] = {}
        for block in re.split(r"^### ", text, flags=re.M)[1:]:
            title, _, body = block.partition("\n")
            rows = [[c.strip() for c in line.strip("|\n ").split("|")] for line in body.splitlines()
                    if line.startswith("|")]
            self.tables[title.strip().lower()] = {
                r[0]: [int(x) for x in r[1:]] for r in rows[2:] if all(re.fullmatch(r"-?\d+", x) for x in r[1:])}

    @staticmethod
    def pieces(fen: str):
        """(piece name, is white, rank 1-8, file 1-8) for each piece."""
        for i, row in enumerate(fen.split()[0].split("/")):
            file = 1
            for ch in row:
                if ch.isdigit():
                    file += int(ch)
                else:
                    yield LETTER[ch.lower()], ch.isupper(), 8 - i, file
                    file += 1

    def score(self, fen: str) -> int:
        if "piece values" in self.tables:
            values = self.tables["piece values"]
            return sum(values.get(n, [0])[0] * (1 if w else -1) for n, w, _, _ in self.pieces(fen))
        middle = end = phase = 0
        for name, white, rank, file in self.pieces(fen):
            own_rank = rank if white else 9 - rank
            column = min(file, 9 - file) - 1
            sign = 1 if white else -1
            middle += sign * self.tables[f"{name}, middlegame"][str(own_rank)][column]
            end += sign * self.tables[f"{name}, endgame"][str(own_rank)][column]
            phase += PHASE.get(name, 0)
        phase = min(phase, 24)
        return middle * phase + end * (24 - phase)
