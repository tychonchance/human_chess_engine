"""Max Calculation: the hand-executed comparison of the candidates.

A pattern such as (3, 3) means three candidates and three replies to each. Moves
at every step come from the human's own intuition (the `propose` callback).
Leaves are scored by the evaluator once captures are dealt with: by following
recaptures on the square of the last capture, scoring at each step ("recaptures"),
or by counting out the winning captures anywhere on the board, playing them, and
scoring only the quiet position that results ("settle", hce.captures). Replies are assumed to be the opponent's best ("best"), or are
weighted by likelihood ("expected"). The intuitive move is kept unless another
candidate beats it by `margin` centipawns.

The intuitive move is worked out first, and a line is dropped as soon as it can no
longer change the choice (`prune`): once one reply refutes a candidate, its other
replies need no work. The choice is the same as without pruning.

A second, richer evaluator may add one positional score to each candidate
(`positional`): the quiet position after the opponent's likeliest reply, never
more than `limit` centipawns either way. It is skipped for a candidate that the
lines alone leave more than that behind.

Every primitive is charged to a Ledger. The evaluator's state is carried along
each line, so a line is charged only for what its moves change.
"""

from __future__ import annotations

import random
from collections import Counter
from dataclasses import dataclass, field
from typing import Callable

import chess

from .captures import LONGEST, settle, winning
from .cost import Ledger, OutOfTime, price
from .evaluators import Evaluator

INF = float("inf")
MATE = 100_000  # centipawns; nearer mates score higher
VALUE = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9, chess.KING: 100}

# (moves from the root) -> [(move, probability)] in order of likelihood
Propose = Callable[[list[chess.Move]], list[tuple[chess.Move, float]]]


@dataclass(kw_only=True)
class Settings:
    backup: str = "best"            # or "expected"
    forcing_replies: bool = False   # add checks and captures to the replies
    captures: str = "recaptures"    # or "settle", or "none"
    prune: bool = True
    margin: float = 0.0             # centipawns
    # Centipawns by which the second, third, ... candidate to come to mind must beat
    # the first. Given, it replaces the margin, and the first candidate is the
    # intuitive move.
    order: tuple[float, ...] = ()
    error_rate: float = 0.0         # chance that one arithmetic step goes wrong
    seed: int = 0


@dataclass
class Result:
    move: chess.Move
    scores: dict[chess.Move, float] = field(default_factory=dict)  # centipawns, for the mover;
    # with pruning, a rejected candidate's score is only an upper bound
    leaves: int = 0
    finished: bool = True


# An average line end under "settle", measured on held-out positions: looks over the
# board, squares counted out, captures played.
SETTLE = {"scan_board": 1.55, "count_exchange": 3.2}
SETTLE_CAPTURES = 0.55


def pattern_seconds(pattern: tuple[int, ...], ev: Evaluator, scale: float = 1.0, captures: str = "recaptures",
                    positional: Evaluator | None = None) -> float:
    """Planned cost of a pattern, before any recaptures. The candidates
    themselves are already proposed, so the root proposal is not included."""
    nodes, ops = 1, Counter()
    for i, width in enumerate(pattern):
        if i:
            ops["propose_candidates"] += nodes
        nodes *= width
        ops["make_unmake_move"] += nodes
        for op, n in ev.nominal_move_ops().items():
            ops[op] += n * nodes
    ops["bookkeeping"] += nodes
    ops["compare_branch"] += nodes
    for op, n in ev.nominal_leaf_ops().items():
        ops[op] += n * nodes
    if positional:
        once = Counter(positional.nominal_leaf_ops())
        for op, n in positional.nominal_move_ops().items():
            once[op] += (2 + SETTLE_CAPTURES) * n
        for op, n in (*SETTLE.items(), ("make_unmake_move", SETTLE_CAPTURES), *once.items()):
            ops[op] += n * pattern[0]
    if captures == "settle":
        ops["make_unmake_move"] += SETTLE_CAPTURES * nodes
        for op, n in (*SETTLE.items(), *((o, SETTLE_CAPTURES * n) for o, n in ev.nominal_move_ops().items())):
            ops[op] += n * nodes
    return price(ops, scale)


def forcing(board: chess.Board) -> list[chess.Move]:
    return [m for m in board.legal_moves if board.is_capture(m) or m.promotion or board.gives_check(m)]


class MaxCalculation:
    def __init__(self, ev: Evaluator, propose: Propose, settings: Settings, ledger: Ledger,
                 positional: Evaluator | None = None):
        self.ev, self.propose, self.s, self.ledger = ev, propose, settings, ledger
        self.positional, self.limit = positional, positional.limit if positional else 0.0
        self.leaves = 0

    def run(self, board: chess.Board, candidates: list[chess.Move], intuitive: chess.Move,
            pattern: tuple[int, ...]) -> Result:
        """Compare the first pattern[0] candidates; `intuitive` is always among them."""
        pool = list(dict.fromkeys(candidates))[:pattern[0]]
        if intuitive not in pool:
            pool = pool[:pattern[0] - 1] + [intuitive]
        # Slips depend only on the seed and the position, so runs repeat exactly.
        self.rng = random.Random(f"{self.s.seed} {board.fen()}")
        self.root, self.us = board.copy(), board.turn
        self.pattern = pattern
        self._pruning = self.s.prune and self.s.backup == "best"
        head = {m: 0.0 if m == intuitive else self.s.margin for m in pool}  # what each must overcome
        if self.s.order:
            intuitive = pool[0]
            head = dict(zip(pool, (0.0, *self.s.order, *[self.s.order[-1]] * len(pool))))
        scores: dict[chess.Move, float] = {}
        try:
            state = self.ev.start(self.root)
            floor = -INF  # what a candidate must beat to be chosen
            for m in [intuitive] + [m for m in pool if m != intuitive]:
                lo = floor + head[m] - self.limit if self._pruning else -INF
                scores[m] = self._child(self.root, state, 0, m, [], 1, lo, INF)
                if self.positional and scores[m] > lo:
                    scores[m] += self._positional(m)
                floor = max(floor, scores[m] - head[m])
        except OutOfTime:
            return Result(intuitive, scores, self.leaves, finished=False)
        best = max(pool, key=lambda m: scores[m] - head[m])  # first of equals: the likelier move
        move = best if scores[best] - head[best] > scores[intuitive] - head[intuitive] else intuitive
        return Result(move, scores, self.leaves)

    def _positional(self, m) -> float:
        """The positional score of a candidate, after the likeliest reply."""
        board = self.root.copy(stack=False)
        state, slip, line = self.positional.start(board), 0.0, [m]
        depth = 0
        while line:
            for move in line:
                ops, depth = self.positional.move_ops(board, move), depth + 1
                self.ledger.charge(Counter(ops) + (Counter(make_unmake_move=1) if depth > 2 else Counter()))
                self.ledger.holds(self.positional.numbers_held * depth + 1, depth)
                state, slip = self.positional.advance(state, board, move), slip + self._slips(ops["add_subtract"] + ops["multiply"])
                board.push(move)
            if board.is_checkmate() or board.is_stalemate() or board.is_insufficient_material():
                return 0.0
            if depth == 1:  # already proposed for the lines
                line = [self.propose([m])[0][0]]
            else:
                move, counted = winning(board) if depth < 2 + LONGEST else (None, 0)
                self.ledger.charge({"scan_board": 1, "count_exchange": counted})
                line = [move] if move else []
        ops = self.positional.leaf_ops(state)
        self.ledger.charge(ops)
        v = self.positional.score(state) / self.positional.unit
        v = (v if self.us == chess.WHITE else -v) + slip + self._slips(ops["add_subtract"] + ops["multiply"])
        return max(-self.limit, min(self.limit, v))

    # Scores below are in centipawns from the point of view of the root's mover. A
    # score at or below `lo`, or at or above `hi`, cannot change the choice.

    def _child(self, board, state, slip, m, line, depth, lo, hi) -> float:
        ops = self.ev.move_ops(board, m)
        self.ledger.charge(Counter(make_unmake_move=1) + ops)
        # Carried along the line: the evaluator's totals, plus the best score so
        # far at each level above.
        self.ledger.holds(self.ev.numbers_held * depth + depth, depth)
        new = self.ev.advance(state, board, m)
        slip += self._slips(ops["add_subtract"] + ops["multiply"])
        capture = board.is_capture(m)
        board.push(m)
        try:
            return self._node(board, new, slip, line + [m], depth, m.to_square if capture else None, lo, hi)
        finally:
            board.pop()

    def _node(self, board, state, slip, line, depth, captured_on, lo, hi) -> float:
        if board.is_checkmate():
            return (MATE - depth) * (-1 if board.turn == self.us else 1)
        if board.is_stalemate() or board.is_insufficient_material() or board.is_repetition(3) \
                or board.halfmove_clock >= 100:
            return 0.0
        if depth == len(self.pattern):
            return self._leaf(board, state, slip, depth, captured_on)
        self.ledger.charge({"propose_candidates": 1})
        moves = self.propose(line)[:self.pattern[depth]]
        ours = board.turn == self.us
        if self.s.forcing_replies and not ours:
            self.ledger.charge({"list_forcing_moves": 1})
            have = {m for m, _ in moves}
            moves = moves + [(m, 0.0) for m in forcing(board) if m not in have]
        values = []
        for m, p in moves:
            v = self._child(board, state, slip, m, line, depth + 1, lo, hi)
            values.append((v, p))
            if self._pruning:
                if ours:
                    lo = max(lo, v)
                else:
                    hi = min(hi, v)
                if lo >= hi:
                    break
        if ours:
            return max(v for v, _ in values)
        total = sum(p for _, p in values)
        if self.s.backup == "expected" and total > 0:
            self.ledger.charge({"multiply": len(values), "add_subtract": len(values)})
            return sum(v * p for v, p in values) / total
        return min(v for v, _ in values)

    def _leaf(self, board, state, slip, depth, captured_on) -> float:
        self.leaves += 1
        if self.s.captures == "settle":
            return self._settled(board, state, slip, depth)
        return self._stand_or_recapture(board, state, slip, depth, captured_on)

    def _settled(self, board, state, slip, depth) -> float:
        board = board.copy(stack=False)
        for m, counted in settle(board):
            self.ledger.charge({"scan_board": 1, "count_exchange": counted})
            if m:
                ops = self.ev.move_ops(board, m)
                depth += 1
                self.ledger.charge(Counter(make_unmake_move=1) + ops)
                self.ledger.holds(self.ev.numbers_held * depth + depth, depth)
                state = self.ev.advance(state, board, m)
                slip += self._slips(ops["add_subtract"] + ops["multiply"])
                board.push(m)
        if board.is_checkmate():
            return (MATE - depth) * (-1 if board.turn == self.us else 1)
        if board.is_stalemate() or board.is_insufficient_material():
            return 0.0
        return self._stand(state, slip)

    def _stand(self, state, slip) -> float:
        ops = self.ev.leaf_ops(state)
        self.ledger.charge(Counter(bookkeeping=1, compare_branch=1) + ops)
        slip += self._slips(ops["add_subtract"] + ops["multiply"])
        v = self.ev.score(state) / self.ev.unit
        return (v if self.us == chess.WHITE else -v) + slip

    def _stand_or_recapture(self, board, state, slip, depth, captured_on) -> float:
        stand = self._stand(state, slip)
        if captured_on is None or self.s.captures == "none":
            return stand
        # The side to move may recapture with its least valuable piece, or stop.
        back = min((m for m in board.legal_moves if m.to_square == captured_on and board.is_capture(m)),
                   key=lambda m: (VALUE[board.piece_type_at(m.from_square)], m.uci()), default=None)
        if back is None:
            return stand
        ops = self.ev.move_ops(board, back)
        self.ledger.charge(Counter(make_unmake_move=1) + ops)
        self.ledger.holds(self.ev.numbers_held * (depth + 1) + depth + 1, depth + 1)
        new = self.ev.advance(state, board, back)
        ours = board.turn == self.us
        board.push(back)
        try:
            if board.is_checkmate():
                after = (MATE - depth - 1) * (1 if ours else -1)
            else:
                self.leaves += 1
                after = self._stand_or_recapture(board, new, slip, depth + 1, captured_on)
        finally:
            board.pop()
        return max(stand, after) if ours else min(stand, after)

    def _slips(self, steps: int) -> float:
        """Centipawns by which `steps` arithmetic steps go wrong: each slip is one
        digit out, in the units or the tens."""
        if not self.s.error_rate:
            return 0.0
        return float(sum(self.rng.choice((-10, -1, 1, 10)) for _ in range(steps)
                         if self.rng.random() < self.s.error_rate))


def alpha_beta(board: chess.Board, ev: Evaluator, depth: int, alpha=-10 * MATE, beta=10 * MATE) -> float:
    """Reference full-width search with the same evaluator: centipawns for the
    side to move. Not something a human can do; it shows what the evaluator is
    worth when intuition does not choose the moves."""
    if board.is_checkmate():
        return -(MATE - board.ply())
    if board.is_stalemate() or board.is_insufficient_material():
        return 0.0
    if depth == 0:
        v = ev.evaluate(board) / ev.unit
        return v if board.turn else -v
    for m in sorted(board.legal_moves, key=lambda m: not board.is_capture(m)):
        board.push(m)
        v = -alpha_beta(board, ev, depth - 1, -beta, -alpha)
        board.pop()
        alpha = max(alpha, v)
        if alpha >= beta:
            break
    return alpha
