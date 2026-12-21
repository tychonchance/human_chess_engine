"""Baseline A (Phase 2): a linear evaluator over piece-square terms and the
positional features of hce.features.

Built to compare positions that share a root, the way Max Calculation uses it:

- The blend is fixed at the root. "taper" keeps a middlegame and an endgame total
  and blends them by the root's phase; "stage" picks one of three tables by the
  root's phase, so there is one total and nothing to multiply.
- With the blend fixed, everything that the root and a leaf share cancels. So a
  human never needs the root's own score: only what changed since the root.

Piece-square terms are carried move by move along a line. Positional features are
compared with the root's at the end of the line, and charged there. The charges
for spotting and counting changes are guesses (config/costs.toml).
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from . import features
from .evaluators import MAX_PHASE, NAMES, PHASE, PIECES, Evaluator, Tapered, changes, digits

HEADS = {"taper": ("middlegame", "endgame"), "stage": ("opening", "middlegame", "endgame")}
STAGES = (17, 9)  # phase from which the opening and the middlegame tables apply
# What a human does at a leaf to find what changed, per feature group.
LOOK = {"mobility": Counter(scan_board=1), "king": Counter(scan_board=1), "threats": Counter(scan_board=1),
        "pawns": Counter(test_pattern=5), "specifics": Counter(test_pattern=1), "tempo": Counter()}


def stage(phase: int) -> int:
    return 0 if phase >= STAGES[0] else 1 if phase >= STAGES[1] else 2


class State:
    __slots__ = ("totals", "phase", "board", "root", "_sides")

    def __init__(self, totals, phase, board, root=None):
        self.totals, self.phase, self.board, self._sides = totals, phase, board, None
        self.root = root or self

    @property
    def sides(self):
        if self._sides is None:
            self._sides = features.both_sides(self.board)
        return self._sides


class Linear(Evaluator):
    def __init__(self, spec: dict):
        self.spec, self.name, self.blend = spec, spec["name"], spec["blend"]
        self.groups = [g for g in features.GROUPS if g in spec["groups"]]
        self.heads = spec["heads"]
        self.split = spec["squares"] == "rank and file"
        self.limit = spec.get("limit", float("inf"))  # centipawns, for a score added to other lines
        self.unit = (MAX_PHASE if self.blend == "taper" else 1) / spec.get("grain", 1)  # of the score, per centipawn
        self.used = 2 if self.blend == "taper" else 1  # totals carried along a line
        self.numbers_held = self.used
        self.squares = [self._table(h["squares"]) for h in self.heads]
        self.weights = [[w for g in features.GROUPS for w in
                         (h["features"][g] if g in self.groups else [0] * len(features.GROUPS[g]))] for h in self.heads]

    def _table(self, sq):
        """[piece][own rank x 4 + mirrored file], material included."""
        if not self.split:
            return sq["table"]
        return [[sq["piece"][t] + sq["rank"][t][i // 4] + sq["file"][t][i % 4] for i in range(32)] for t in range(6)]

    @classmethod
    def load(cls, file: Path) -> "Linear":
        return cls(json.loads(Path(file).read_text()))

    def _active(self, phase):
        return (0, 1) if self.blend == "taper" else (stage(phase),)

    def start(self, board, phase: int | None = None):
        """`phase` overrides the position's own, as when the root's is kept."""
        pieces = board.piece_map().items()
        if phase is None:
            phase = min(MAX_PHASE, sum(PHASE[p.piece_type] for _, p in pieces))
        totals = []
        for h in self._active(phase):
            t = self.squares[h]
            totals.append(sum(t[p.piece_type - 1][Tapered.index(sq, p.color)] * (1 if p.color else -1)
                              for sq, p in pieces))
        return State(tuple(totals), phase, board.copy(stack=False))

    def advance(self, state, board, m):
        totals = list(state.totals)
        ch = changes(board, m)
        for j, h in enumerate(self._active(state.phase)):
            t = self.squares[h]
            for piece, sq, colour, n in ch:
                totals[j] += (n if colour else -n) * t[piece - 1][Tapered.index(sq, colour)]
        after = board.copy(stack=False)
        after.push(m)
        return State(tuple(totals), state.phase, after, state.root)

    def _blend(self, values, phase):
        return values[0] * phase + values[1] * (MAX_PHASE - phase) if self.blend == "taper" else values[0]

    def score(self, state):
        if not self.groups:
            return self._blend(state.totals, state.phase)
        net = [a - b for a, b in zip(*state.sides)]
        return self._blend([t + sum(w * x for w, x in zip(self.weights[h], net) if x)
                            for t, h in zip(state.totals, self._active(state.phase))], state.phase)

    def breakdown(self, board):
        s = self.start(board)
        heads, out = self._active(s.phase), {}
        for p in PIECES:
            out[NAMES[p]] = self._blend([sum(self.squares[h][p - 1][Tapered.index(sq, c.color)] * (1 if c.color else -1)
                                             for sq, c in board.piece_map().items() if c.piece_type == p)
                                         for h in heads], s.phase)
        net = [a - b for a, b in zip(*s.sides)]
        for g in self.groups:
            r = features.SLICE[g]
            out[f"{g} features"] = self._blend([sum(w * x for w, x in zip(self.weights[h][r], net[r])) for h in heads], s.phase)
        return out

    # --- what a human does ---

    def move_ops(self, board, m):
        """Piece-square terms: look up and add what the move changed."""
        n = 0
        ch = changes(board, m)
        if not self.split:
            n = len(ch)
        else:
            moved = ch[:2] if not m.promotion else []
            pairs = [moved] + ([ch[2:]] if board.is_castling(m) else [])
            for pair in pairs:
                if len(pair) == 2:  # the piece's own value cancels
                    a, b = (Tapered.index(sq, c) for _, sq, c, _ in pair)
                    n += 2 * (a // 4 != b // 4) + 2 * (a % 4 != b % 4)
            rest = len(ch) - sum(len(p) for p in pairs)
            n += 3 * rest  # piece, rank and file values
        return Counter(recall_value=n * self.used, add_subtract=n * self.used)

    def leaf_ops(self, state):
        ops = Counter(self.score_ops())
        if state.root is state:
            return ops
        for g in self.groups:
            if g == "pawns" and state.board.pawns == state.root.board.pawns \
                    and state.board.occupied_co[0] & state.board.pawns == state.root.board.occupied_co[0] & state.root.board.pawns:
                continue  # no pawn moved: nothing to look at
            ops += LOOK[g]
            r = features.SLICE[g]
            n = sum(abs(a - b) for now, then in zip(state.sides, state.root.sides) for a, b in zip(now[r], then[r]))
            if g == "mobility":  # a piece that changed step leaves one entry and enters another
                ops["count_squares"] += n
            ops["recall_value"] += n * self.used
            ops["add_subtract"] += n * self.used
        return ops

    def score_ops(self):
        return Counter(multiply=2, add_subtract=1) if self.blend == "taper" else Counter()

    def nominal_leaf_ops(self):
        return Counter(self.spec.get("nominal_leaf", {})) or self.score_ops()

    def full_ops(self, board):
        s = self.start(board)
        n = len(board.piece_map()) * (3 if self.split else 1)
        ops = Counter(recall_value=n, add_subtract=n)
        for g in self.groups:
            r = features.SLICE[g]
            k = sum(abs(x) for side in s.sides for x in side[r])
            ops += LOOK[g]
            ops["recall_value"] += k
            ops["add_subtract"] += k
            if g == "mobility":
                ops["count_squares"] += k
        ops["recall_value"] *= self.used
        ops["add_subtract"] *= self.used
        return ops + self.score_ops()

    def memory(self):
        vals = []
        for h, w in zip(self.heads, self.weights):
            sq = h["squares"]
            if self.split:
                vals += [v for v in sq["piece"][:5]] + [v for t, r in enumerate(sq["rank"]) for i, v in enumerate(r)
                                                         if t or 0 < i < 7] + [v for f in sq["file"] for v in f]
            else:
                vals += [v for t, r in enumerate(sq["table"]) for i, v in enumerate(r) if t or 0 < i // 4 < 7]
            vals += [v for g in self.groups for v in w[features.SLICE[g]]]
        return {"parameters": len(vals), "values": len(vals), "digits": sum(map(digits, vals)),
                "tables": len(self.heads) * ((3 if self.split else 6) + len(self.groups))}

    def export(self):
        return dict(self.spec)
