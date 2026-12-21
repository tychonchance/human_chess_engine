"""Evaluators: memorised scoring rules, behind one interface.

Every evaluator scores a position as an integer from White's point of view and
supports the ways a human would use it:

    start(board)              state for a position, computed in full
    advance(state, board, m)  state after move m (board is still before m); the old
                              state is untouched, so unmaking a move is free
    score(state)              integer score, White's point of view
    evaluate(board)           score(start(board))
    delta(board, m)           score change caused by m
    breakdown(board)          per-term values that add up to the score
    move_ops(board, m)        primitives a human performs to advance over m
    score_ops()               primitives to turn a state into a score
    leaf_ops(state)           the same at the end of a line, with whatever the
                              evaluator must look for there (default: score_ops)
    full_ops(board)           primitives to evaluate from nothing
    memory()                  values and digits to memorise
    export()                  plain data for the manual (see hce.manual)

Primitives are the names in config/costs.toml [seconds], so the cost meter can
price any design. `unit` is the number of score points in one centipawn.
"""

from __future__ import annotations

import json
import random
from abc import ABC, abstractmethod
from collections import Counter
from pathlib import Path

import chess

from .config import ROOT

PIECES = (chess.PAWN, chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN, chess.KING)
NAMES = {p: chess.piece_name(p) for p in PIECES}
PHASE = {chess.PAWN: 0, chess.KNIGHT: 1, chess.BISHOP: 1, chess.ROOK: 2, chess.QUEEN: 4, chess.KING: 0}
MAX_PHASE = 24


def changes(board: chess.Board, m: chess.Move) -> list[tuple[int, int, bool, int]]:
    """What a move does to the pieces: (piece type, square, colour, +1 or -1)."""
    us = board.turn
    piece = board.piece_type_at(m.from_square)
    out = [(piece, m.from_square, us, -1), (m.promotion or piece, m.to_square, us, +1)]
    if board.is_castling(m):
        rank = chess.square_rank(m.from_square)
        kingside = chess.square_file(m.to_square) > chess.square_file(m.from_square)
        out.append((chess.ROOK, chess.square(7 if kingside else 0, rank), us, -1))
        out.append((chess.ROOK, chess.square(5 if kingside else 3, rank), us, +1))
    elif board.is_en_passant(m):
        out.append((chess.PAWN, chess.square(chess.square_file(m.to_square),
                                             chess.square_rank(m.from_square)), not us, -1))
    else:
        victim = board.piece_type_at(m.to_square)
        if victim:
            out.append((victim, m.to_square, not us, -1))
    return out


def digits(v: int) -> int:
    return len(str(abs(v)))


class Evaluator(ABC):
    name: str
    unit: int = 1

    @abstractmethod
    def start(self, board): ...

    @abstractmethod
    def advance(self, state, board, m): ...

    @abstractmethod
    def score(self, state) -> int: ...

    @abstractmethod
    def breakdown(self, board) -> dict[str, int]: ...

    @abstractmethod
    def move_ops(self, board, m) -> Counter: ...

    @abstractmethod
    def score_ops(self) -> Counter: ...

    @abstractmethod
    def full_ops(self, board) -> Counter: ...

    @abstractmethod
    def memory(self) -> dict: ...

    @abstractmethod
    def export(self) -> dict: ...

    numbers_held = 1  # running totals carried along a line

    def evaluate(self, board) -> int:
        return self.score(self.start(board))

    def delta(self, board, m) -> int:
        s = self.start(board)
        return self.score(self.advance(s, board, m)) - self.score(s)

    def leaf_ops(self, state) -> Counter:
        """Primitives to score the end of a line that began at the root."""
        return self.score_ops()

    def nominal_leaf_ops(self) -> Counter:
        """Typical cost of scoring a leaf, for planning."""
        return self.score_ops()

    def nominal_move_ops(self) -> Counter:
        """Typical cost of one move, for planning: a quiet knight move."""
        return self.move_ops(chess.Board(), chess.Move.from_uci("g1f3"))


class Material(Evaluator):
    """Piece values only."""

    name = "material"

    def __init__(self, values: dict[str, int] | None = None):
        v = values or {"pawn": 100, "knight": 300, "bishop": 300, "rook": 500, "queen": 900}
        self.values = {p: v.get(NAMES[p], 0) for p in PIECES}

    def start(self, board):
        return sum(self.values[p.piece_type] * (1 if p.color else -1) for p in board.piece_map().values())

    def _moving(self, board, m):
        net = Counter()
        for piece, _, colour, sign in changes(board, m):
            net[piece, colour] += sign
        return [(p, c, n) for (p, c), n in net.items() if n and self.values[p]]

    def advance(self, state, board, m):
        return state + sum(self.values[p] * n * (1 if c else -1) for p, c, n in self._moving(board, m))

    def score(self, state):
        return state

    def breakdown(self, board):
        out = {NAMES[p]: 0 for p in PIECES if self.values[p]}
        for p in board.piece_map().values():
            if self.values[p.piece_type]:
                out[NAMES[p.piece_type]] += self.values[p.piece_type] * (1 if p.color else -1)
        return out

    def move_ops(self, board, m):
        n = len(self._moving(board, m))
        return Counter(recall_value=n, add_subtract=n)

    def score_ops(self):
        return Counter()

    def full_ops(self, board):
        n = sum(1 for p in board.piece_map().values() if self.values[p.piece_type])
        return Counter(recall_value=n, add_subtract=n)

    def memory(self):
        vals = [v for v in self.values.values() if v]
        return {"parameters": len(vals), "values": len(vals), "digits": sum(map(digits, vals)), "tables": 1}

    def export(self):
        return {"kind": "material", "name": self.name, "values": {NAMES[p]: v for p, v in self.values.items() if v}}


class Tapered(Evaluator):
    """Piece-square tables with a middlegame and an endgame value per entry.

    Tables are indexed by piece and by square seen from the piece's own side,
    with files mirrored onto a-d, and already include material: 6 x 32 x 2
    values. Score = middlegame x phase + endgame x (24 - phase). The usual
    division by 24 is skipped, because a human only compares scores; so `unit`
    is 24 points per centipawn.
    """

    unit = MAX_PHASE
    numbers_held = 3  # middlegame total, endgame total, phase

    def __init__(self, mg: list[list[int]], eg: list[list[int]], name: str = "tapered"):
        self.mg, self.eg, self.name = mg, eg, name

    @classmethod
    def load(cls, file: Path) -> "Tapered":
        d = json.loads(Path(file).read_text())
        return cls(d["mg"], d["eg"], d.get("name", Path(file).stem))

    @staticmethod
    def index(square: int, colour: bool) -> int:
        """0-31: rank from the piece's own side x 4 + mirrored file."""
        rank, file = chess.square_rank(square), chess.square_file(square)
        return (rank if colour else 7 - rank) * 4 + min(file, 7 - file)

    def start(self, board):
        mg = eg = phase = 0
        for sq, p in board.piece_map().items():
            i, sign, t = self.index(sq, p.color), 1 if p.color else -1, p.piece_type - 1
            mg += sign * self.mg[t][i]
            eg += sign * self.eg[t][i]
            phase += PHASE[p.piece_type]
        return mg, eg, phase

    def advance(self, state, board, m):
        mg, eg, phase = state
        for piece, sq, colour, n in changes(board, m):
            i, sign = self.index(sq, colour), n if colour else -n
            mg += sign * self.mg[piece - 1][i]
            eg += sign * self.eg[piece - 1][i]
            phase += n * PHASE[piece]
        return mg, eg, phase

    def score(self, state):
        mg, eg, phase = state
        phase = min(phase, MAX_PHASE)  # early promotions
        return mg * phase + eg * (MAX_PHASE - phase)

    def breakdown(self, board):
        phase = min(self.start(board)[2], MAX_PHASE)
        out = {NAMES[p]: 0 for p in PIECES}
        for sq, p in board.piece_map().items():
            i, t = self.index(sq, p.color), p.piece_type - 1
            v = self.mg[t][i] * phase + self.eg[t][i] * (MAX_PHASE - phase)
            out[NAMES[p.piece_type]] += v if p.color else -v
        return out

    def move_ops(self, board, m):
        ch = changes(board, m)
        phase_changes = sum(1 for c in ch if PHASE[c[0]]) if len(ch) > 2 or m.promotion else 0
        if board.is_castling(m):
            phase_changes = 0
        elif phase_changes:  # the moving piece itself leaves the phase unchanged
            phase_changes = sum(1 for p, _, c, _ in ch if PHASE[p] and (c != board.turn or m.promotion))
        return Counter(recall_value=2 * len(ch), add_subtract=2 * len(ch) + phase_changes)

    def score_ops(self):
        # 24 - phase, two products, one sum.
        return Counter(multiply=2, add_subtract=2)

    def full_ops(self, board):
        n = len(board.piece_map())
        return Counter(recall_value=2 * n, add_subtract=3 * n) + self.score_ops()

    def memory(self):
        vals = [v for tables in (self.mg, self.eg) for t, table in enumerate(tables)
                for i, v in enumerate(table) if not (t == 0 and i // 4 in (0, 7))]
        return {"parameters": 2 * 6 * 32, "values": len(vals), "digits": sum(map(digits, vals)), "tables": 12}

    def export(self):
        return {"kind": "tapered", "name": self.name, "mg": self.mg, "eg": self.eg}


class SmallNet(Evaluator):
    """Deutsch's shape: 773 inputs, two hidden layers with ReLU, one output, all
    integers. The first layer is kept as running totals and updated per move; the
    dense layers are recomputed at every score. Phase 3 trains the real one; here
    it proves that the interface carries nonlinear evaluators.

    Inputs: 12 piece kinds x 64 squares, White to move, four castling rights.
    """

    def __init__(self, w1, b1, w2, b2, w3, b3, name="smallnet", unit=1, nominal_leaf=None,
                 limit=float("inf")):
        self.w1, self.b1, self.w2, self.b2, self.w3, self.b3 = w1, b1, w2, b2, w3, b3
        self.name, self.unit, self.nominal = name, unit, nominal_leaf
        self.numbers_held = len(b1)
        self.limit = limit  # centipawns, for a score added to other lines (hce.calc)

    @classmethod
    def load(cls, file: Path) -> "SmallNet":
        d = json.loads(Path(file).read_text())
        return cls(*(d[k] for k in ("w1", "b1", "w2", "b2", "w3", "b3")), d["name"], d["unit"], d.get("nominal_leaf"),
                   **{k: d[k] for k in ("material", "limit") if k in d})

    @classmethod
    def random(cls, hidden=(16, 16), seed=0, inputs=773, name="smallnet-random"):
        rng = random.Random(seed)
        def mat(rows, cols):
            return [[rng.randint(-9, 9) for _ in range(cols)] for _ in range(rows)]
        h1, h2 = hidden
        return cls(mat(inputs, h1), mat(1, h1)[0], mat(h1, h2), mat(1, h2)[0],
                   [r[0] for r in mat(h2, 1)], rng.randint(-9, 9), name)

    @staticmethod
    def _piece(piece, square, colour):
        return ((0 if colour else 6) + piece - 1) * 64 + square

    @staticmethod
    def _flags(turn, rights):
        out = [768] if turn else []
        return out + [769 + i for i, sq in enumerate((chess.H1, chess.A1, chess.H8, chess.A8))
                      if rights & chess.BB_SQUARES[sq]]

    @staticmethod
    def _rights_after(board, m):
        rights = board.clean_castling_rights()
        rights &= ~(chess.BB_SQUARES[m.from_square] | chess.BB_SQUARES[m.to_square])
        if board.piece_type_at(m.from_square) == chess.KING:
            rights &= ~(chess.BB_RANK_1 if board.turn else chess.BB_RANK_8)
        return rights

    def _diff(self, board, m):
        add, sub = [], []
        for piece, sq, colour, n in changes(board, m):
            (add if n > 0 else sub).append(self._piece(piece, sq, colour))
        before = set(self._flags(board.turn, board.clean_castling_rights()))
        after = set(self._flags(not board.turn, self._rights_after(board, m)))
        return add + sorted(after - before), sub + sorted(before - after)

    def start(self, board):
        acc = list(self.b1)
        feats = [self._piece(p.piece_type, sq, p.color) for sq, p in board.piece_map().items()]
        for f in feats + self._flags(board.turn, board.clean_castling_rights()):
            acc = [a + w for a, w in zip(acc, self.w1[f])]
        return tuple(acc)

    def advance(self, state, board, m):
        add, sub = self._diff(board, m)
        acc = list(state)
        for f in add:
            acc = [a + w for a, w in zip(acc, self.w1[f])]
        for f in sub:
            acc = [a - w for a, w in zip(acc, self.w1[f])]
        return tuple(acc)

    def _hidden(self, state):
        h1 = [max(0, a) for a in state]
        return [max(0, b + sum(h * self.w2[i][j] for i, h in enumerate(h1))) for j, b in enumerate(self.b2)]

    def score(self, state):
        return self.b3 + sum(h * w for h, w in zip(self._hidden(state), self.w3))

    def breakdown(self, board):
        h2 = self._hidden(self.start(board))
        return {"bias": self.b3, **{f"unit {j}": h * w for j, (h, w) in enumerate(zip(h2, self.w3))}}

    def move_ops(self, board, m):
        add, sub = self._diff(board, m)
        n = (len(add) + len(sub)) * len(self.b1)
        return Counter(recall_value=n, add_subtract=n)

    def score_ops(self):
        h1, h2 = len(self.b1), len(self.b2)
        n = h1 * h2 + h2
        return Counter(recall_value=n, multiply=n, add_subtract=n, compare_branch=h1 + h2)

    def leaf_ops(self, state):
        """A unit at zero passes nothing on, so a human skips its products."""
        h1, h2 = sum(a > 0 for a in state), sum(h > 0 for h in self._hidden(state))
        n = h1 * len(self.b2) + h2
        return Counter(recall_value=n, multiply=n, add_subtract=n, compare_branch=len(self.b1) + len(self.b2))

    def nominal_leaf_ops(self):
        return Counter(self.nominal or self.score_ops())

    def full_ops(self, board):
        n = (len(board.piece_map()) + 5) * len(self.b1)
        return Counter(recall_value=n, add_subtract=n) + self.score_ops()

    def memory(self):
        vals = [v for r in self.w1 for v in r] + self.b1 + [v for r in self.w2 for v in r] + self.b2 + self.w3 + [self.b3]
        return {"parameters": len(vals), "values": len(vals), "digits": sum(map(digits, vals)), "tables": 6}

    def export(self):
        return {"kind": "smallnet", "name": self.name, "w1": self.w1, "b1": self.b1, "w2": self.w2,
                "b2": self.b2, "w3": self.w3, "b3": self.b3, "unit": self.unit, "nominal_leaf": self.nominal,
                **({"limit": self.limit} if self.limit < float("inf") else {})}


class MaterialNet(SmallNet):
    """Material counting plus a small network that scores only what material misses.
    Piece values are whole numbers in the network's own units."""

    def __init__(self, *args, material: dict[str, int], **kw):
        super().__init__(*args, **kw)
        self.material, self.numbers_held = Material(material), self.numbers_held + 1

    def start(self, board):
        return super().start(board), self.material.start(board)

    def advance(self, state, board, m):
        return super().advance(state[0], board, m), self.material.advance(state[1], board, m)

    def score(self, state):
        return super().score(state[0]) + state[1]

    def breakdown(self, board):
        h2 = self._hidden(self.start(board)[0])
        return {"bias": self.b3, **{f"unit {j}": h * w for j, (h, w) in enumerate(zip(h2, self.w3))},
                **self.material.breakdown(board)}

    def move_ops(self, board, m):
        return super().move_ops(board, m) + self.material.move_ops(board, m)

    def score_ops(self):
        return super().score_ops() + Counter(add_subtract=1)

    def leaf_ops(self, state):
        return super().leaf_ops(state[0]) + Counter(add_subtract=1)

    def full_ops(self, board):
        return super().full_ops(board) + self.material.full_ops(board)

    def memory(self):
        a, b = super().memory(), self.material.memory()
        return {k: a[k] + b[k] for k in a}

    def export(self):
        return super().export() | {"material": self.material.export()["values"]}


def make_evaluator(spec: str) -> Evaluator:
    """'material', 'smallnet-random', or the path of a weights file (repo-relative)."""
    if spec == "material":
        return Material()
    if spec == "smallnet-random":
        return SmallNet.random()
    file = ROOT / spec
    if file.suffix == ".json" and file.exists():
        kind = json.loads(file.read_text())["kind"]
        if kind == "linear":
            from .linear import Linear
            return Linear.load(file)
        if kind == "smallnet":
            return (MaterialNet if "material" in json.loads(file.read_text()) else SmallNet).load(file)
        return Tapered.load(file)
    raise ValueError(f"unknown evaluator {spec!r}")
