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
        self.text = text.replace("Phase: count", "phase: count")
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
        if "phase: count 1 for each knight" in self.text and "Look up each piece" in self.text:
            return Linear(self.tables, self.text).score(fen)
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


STEPS = {"knight": [(1, 2), (2, 1), (2, -1), (1, -2), (-1, -2), (-2, -1), (-2, 1), (-1, 2)],
         "bishop": [(1, 1), (1, -1), (-1, 1), (-1, -1)], "rook": [(1, 0), (-1, 0), (0, 1), (0, -1)]}
STEPS["queen"] = STEPS["king"] = STEPS["bishop"] + STEPS["rook"]
WORTH = {"pawn": 1, "knight": 3, "bishop": 3, "rook": 5, "queen": 9, "king": 100}


class Linear:
    """Follows the manual's linear scoring rule, square by square."""

    def __init__(self, tables, text):
        self.t, self.taper = tables, "Keep two totals" in text
        self.split = "piece values" in tables

    def score(self, fen):
        board = {(f, r): (n, w) for n, w, r, f in Manual.pieces(fen)}
        phase = min(24, sum(PHASE.get(n, 0) for n, _ in board.values()))
        names = ["opening", "middlegame", "endgame"]
        if self.taper:
            return self.total(board, fen, "middlegame", 0) * phase + self.total(board, fen, "endgame", 1) * (24 - phase)
        i = 0 if phase >= 17 else 1 if phase >= 9 else 2
        return self.total(board, fen, names[i], i)

    def total(self, board, fen, head, column):
        total = 0
        for (f, r), (n, white) in board.items():
            own, col = r if white else 9 - r, min(f, 9 - f) - 1
            order = ["pawn", "knight", "bishop", "rook", "queen", "king"].index(n)
            if self.split:
                v = self.t["piece values"][n][column] + self.t[f"rank values, {head}"][str(own)][order] \
                    + self.t[f"file values, {head}"][["a/h", "b/g", "c/f", "d/e"][col]][order]
            else:
                v = self.t[f"{n}, {head}"][str(own)][col]
            total += v if white else -v
        for white in (True, False):
            # See the board from this side: ranks counted from its own edge.
            mine = {(f, r if white else 9 - r): n for (f, r), (n, w) in board.items() if w == white}
            foes = {(f, r if white else 9 - r): n for (f, r), (n, w) in board.items() if w != white}
            side = sum(self.t[table][row][column] * times
                       for table, row, times in self.features(mine, foes, (fen.split()[1] == "w") == white) if table in self.t)
            total += side if white else -side
        return total

    @staticmethod
    def attacks(mine, foes, up):
        """Each piece with the squares it attacks."""
        out = []
        for (f, r), n in mine.items():
            if n == "pawn":
                out.append((n, (f, r), {(f - 1, r + up), (f + 1, r + up)}))
                continue
            hit = set()
            for df, dr in STEPS[n]:
                x, y = f + df, r + dr
                while 1 <= x <= 8 and 1 <= y <= 8:
                    hit.add((x, y))
                    if n in ("knight", "king") or (x, y) in mine or (x, y) in foes:
                        break
                    x, y = x + df, y + dr
            out.append((n, (f, r), hit))
        return out

    def features(self, mine, foes, moving):
        ours, theirs = self.attacks(mine, foes, 1), self.attacks(foes, mine, -1)
        guarded_by_foe_pawn = {s for n, _, hit in theirs if n == "pawn" for s in hit}
        guarded_by_pawn = {s for n, _, hit in ours if n == "pawn" for s in hit}
        # mobility
        for n, _, hit in ours:
            if n in ("knight", "bishop", "rook", "queen") and "mobility" in self.t:
                moves = len([s for s in hit if s not in mine and s not in guarded_by_foe_pawn])
                for row in self.t["mobility"]:
                    name, _, span = row.partition(": ")
                    low, _, high = span.removesuffix("+").partition("-")
                    if name == n and int(low) <= moves and (span.endswith("+") or moves <= int(high or low)):
                        yield "mobility", row, 1
        # pawns
        pawns = [s for s, n in mine.items() if n == "pawn"]
        bad = [s for s, n in foes.items() if n == "pawn"]
        for f, r in pawns:
            near = [(x, y) for x, y in pawns if abs(x - f) == 1]
            if not any(abs(x - f) <= 1 and y > r for x, y in bad):
                yield "pawns", f"passed, rank {r}", 1
            if any(y == r for _, y in near) or (f, r) in guarded_by_pawn:
                yield "pawns", f"connected, rank {r}", 1
            if not near:
                yield "pawns", "isolated", 1
            if any(x == f and y > r for x, y in pawns):
                yield "pawns", "doubled", 1
            if near and not any(y <= r for _, y in near) and (f, r + 1) in guarded_by_foe_pawn:
                yield "pawns", "backward", 1
        # king
        (kf, kr), = [s for s, n in mine.items() if n == "king"]
        around = [x for x in (kf - 1, kf, kf + 1) if 1 <= x <= 8]
        shield = len([1 for f, r in pawns if f in around and 1 <= r - kr <= 2])
        if shield < 3:
            yield "king", ["no shield pawns", "1 shield pawn", "2 shield pawns"][shield], 1
        for x in around:
            if x not in [f for f, _ in pawns]:
                yield "king", "half-open file" if x in [f for f, _ in bad] else "open file", 1
        for f, r in bad:
            if f in around and 1 <= r - kr <= 4:
                yield "king", "near storm pawn" if r - kr <= 2 else "far storm pawn", 1
        attackers = len([1 for n, _, hit in theirs if n not in ("pawn", "king")
                         and any(max(abs(x - kf), abs(y - kr)) <= 1 for x, y in hit)])
        if attackers:
            yield "king", {1: "1 attacker", 2: "2 attackers", 3: "3 attackers"}.get(attackers, "4+ attackers"), 1
        # threats
        protected = {s for _, _, hit in ours for s in hit}
        for s, n in mine.items():
            by = [m for m, _, hit in theirs if s in hit]
            if n != "king" and by and (s not in protected or min(WORTH[m] for m in by) < WORTH[n]):
                yield "threats", f"{n} in danger, {'to move' if moving else 'waiting'}", 1
        # specifics
        bishops = [s for s, n in mine.items() if n == "bishop"]
        if len(bishops) >= 2:
            yield "specifics", "bishop pair", 1
        for (f, r), n in mine.items():
            if n == "rook":
                if f not in [x for x, _ in pawns]:
                    yield "specifics", "rook on half-open file" if f in [x for x, _ in bad] else "rook on open file", 1
                if r == 7:
                    yield "specifics", "rook on rank 7", 1
            if n in ("knight", "bishop") and (f, r) in guarded_by_pawn:
                yield "specifics", "minor piece guarded by pawn", 1
                if n == "knight" and 4 <= r <= 6 and not any(abs(x - f) == 1 and y > r for x, y in bad):
                    yield "specifics", "knight outpost", 1
        for f, r in bishops:
            yield "specifics", "pawn on own bishop's colour", len([1 for x, y in pawns if (x + y + f + r) % 2 == 0])
        if moving:
            yield "tempo", "to move", 1
