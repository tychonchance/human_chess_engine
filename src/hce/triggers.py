"""Critical-move triggers: swappable rules for when the hybrid player calculates.

A trigger sees the position and the intuition model's candidates and returns a
Decision: whether the move is critical, and the human seconds the decision cost.
Select one by name (and threshold) wherever a player is configured, e.g. the
hybrid player's `trigger` and `threshold` UCI options.

    every      always critical (the every-move ceiling); free
    oracle     critical when the judge's best candidate beats the intuition move
               by more than `threshold` in expected score; ceiling studies only
    rule       the manual's board rule, charged every move at the configured cap
    capture    some capture is legal: the simplest check a person can make; free
    men        at least `threshold` men are on the board: the stage of the game alone,
               a control for checks that mostly fire before the endgame; free
    attacks    the attack count: material is within 2 points, and at least `threshold` men
               are attacked, counting each attacker, on both sides (hce.forcing); free
    questions  up to 6 yes/no questions expect at least `threshold` costly mistakes in 40
               such moves (hce.danger); free
    network    the 2-unit network trained to foresee mistakes gives at least `threshold`; free
    policy     the human's own sense: the top move's probability is below
               `threshold`; free (Gate 0 calibration: 0.63)
    critical   a perfect warning: the best legal move beats the second best by
               `threshold` in expected score, whoever is playing; ceiling studies only
    surprise   the same, weighted by how unsure the player is of the likeliest
               move, so that obvious recaptures don't count; ceiling studies only
    hidden     the same for a node-limited Stockfish: critical counts only when the
               player's first thought isn't the best move; ceiling studies only
    unsettled  a node-limited Stockfish's own sense: its choice changed in the second half
               of its usual thinking; free, since it was thinking anyway
    random     a share `threshold` of moves, picked by the position alone; shows what
               the same extra thinking adds in the wrong places
    maiavalue  the value head spreads the top-k by more than `threshold`; free

To add a trigger, subclass Trigger and register it in TRIGGERS. A trained
trigger is just another subclass.

Labels for training a trigger: the hybrid player can record, on every move, the
gap in expected score between the judge's best candidate and the intuition move
(`record_labels`), so that "needed calculating" can be learnt later.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Callable

import chess

from .config import costs_cfg


@dataclass
class Context:
    board: chess.Board
    candidates: list            # hybrid.Candidate, in policy order
    k: int
    pool: list[chess.Move]      # what the judge may choose from
    sampled: chess.Move         # the intuition model's own move
    judge: Callable[[list[chess.Move]], dict[chess.Move, float]]
    lead: Callable[[], float] = lambda: 0.0  # of the best legal move over the second best
    misled: Callable[[], bool] = lambda: False  # the player's first thought isn't the best move
    unsettled: Callable[[], bool] = lambda: False  # its choice changed as it thought


@dataclass
class Decision:
    critical: bool
    human_seconds: float = 0.0
    scores: dict = field(default_factory=dict)  # judge scores, if computed


class Trigger:
    name = "base"

    def __init__(self, threshold: float = 0.0):
        self.threshold = threshold

    def decide(self, ctx: Context) -> Decision:
        raise NotImplementedError


class Every(Trigger):
    name = "every"

    def decide(self, ctx):
        return Decision(True)


class Oracle(Trigger):
    name = "oracle"

    def decide(self, ctx):
        scores = ctx.judge(list(dict.fromkeys(ctx.pool + [ctx.sampled])))
        best = max(scores[m] for m in ctx.pool if m in scores)
        return Decision(best - scores.get(ctx.sampled, 0.0) > self.threshold, 0.0, scores)


class Critical(Trigger):
    name = "critical"

    def decide(self, ctx):
        return Decision(ctx.lead() >= self.threshold)


class Surprise(Trigger):
    name = "surprise"

    def decide(self, ctx):
        return Decision(ctx.lead() * (1 - ctx.candidates[0].policy) >= self.threshold)


class Hidden(Trigger):
    name = "hidden"

    def decide(self, ctx):
        return Decision(ctx.lead() >= self.threshold and ctx.misled())


class Unsettled(Trigger):
    name = "unsettled"

    def decide(self, ctx):
        return Decision(ctx.unsettled())


class Capture(Trigger):
    name = "capture"

    def decide(self, ctx):
        return Decision(any(ctx.board.is_capture(m) for m in ctx.board.legal_moves))


class Men(Trigger):
    name = "men"

    def decide(self, ctx):
        return Decision(chess.popcount(ctx.board.occupied) >= self.threshold)


class Attacks(Trigger):
    name = "attacks"

    def decide(self, ctx):
        count, apart = attack_count(ctx.board)
        return Decision(apart <= LEVEL and count >= self.threshold)


class Questions(Trigger):
    name = "questions"

    def decide(self, ctx):
        from .danger import questions
        return Decision(questions(ctx.board) >= self.threshold)


class Network(Trigger):
    name = "network"

    def decide(self, ctx):
        from .danger import network
        return Decision(network(ctx.board) >= self.threshold)


class Random(Trigger):
    name = "random"

    def decide(self, ctx):
        return Decision(random.Random(ctx.board.fen()).random() < self.threshold)


class Policy(Trigger):
    name = "policy"

    def decide(self, ctx):
        return Decision(ctx.candidates[0].policy < self.threshold)


class MaiaValue(Trigger):
    name = "maiavalue"

    def decide(self, ctx):
        vals = [c.value for c in ctx.candidates[:ctx.k]]
        return Decision(len(vals) > 1 and max(vals) - min(vals) > self.threshold)


class Rule(Trigger):
    name = "rule"

    def decide(self, ctx):
        return Decision(rule_trigger(ctx.board), costs_cfg()["seconds"]["rule_trigger_cap"])


VALUE = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9, chess.KING: 100}


LEVEL = 2  # points: material is level up to this


def attack_count(board: chess.Board) -> tuple[int, int]:
    """Attacks of a man on an enemy man, both sides, and how far apart the sides are in points."""
    points = sum((VALUE[p.piece_type] % 100) * (1 if p.color else -1) for p in board.piece_map().values())
    return sum(len(board.attackers(not c, s)) for c in chess.COLORS for s in chess.SquareSet(board.occupied_co[c])), abs(points)


def _under_threat(board: chess.Board, sq: int) -> bool:
    """Piece on sq is attacked by a cheaper piece, or attacked and undefended."""
    piece = board.piece_at(sq)
    attackers = board.attackers(not piece.color, sq)
    if not attackers:
        return False
    if not board.attackers(piece.color, sq):
        return True
    return min(VALUE[board.piece_type_at(a)] for a in attackers) < VALUE[piece.piece_type]


def rule_trigger(board: chess.Board) -> bool:
    """The manual's critical-move rule, checkable at a glance:
    1. I am in check, or the opponent's last move was a capture;
    2. one of my pieces is attacked by a cheaper piece, or attacked and undefended;
    3. I can capture an undefended piece, or a piece worth at least the capturer;
    4. three or more enemy pieces bear on my king's zone.
    """
    if board.is_check():
        return True
    if board.move_stack:
        last = board.pop()
        was_capture = board.is_capture(last)
        board.push(last)
        if was_capture:
            return True
    us = board.turn
    for sq in board.pieces(chess.PAWN, us) | board.pieces(chess.KNIGHT, us) | board.pieces(chess.BISHOP, us) \
            | board.pieces(chess.ROOK, us) | board.pieces(chess.QUEEN, us):
        if _under_threat(board, sq):
            return True
    for m in board.legal_moves:
        if board.is_capture(m) and not board.is_en_passant(m):
            victim = board.piece_type_at(m.to_square)
            if VALUE[victim] >= VALUE[board.piece_type_at(m.from_square)] or not board.attackers(not us, m.to_square):
                return True
    king = board.king(us)
    zone = chess.SquareSet(chess.BB_KING_ATTACKS[king]) | chess.SquareSet.from_square(king)
    attackers = set()
    for sq in zone:
        attackers |= set(board.attackers(not us, sq))
    return len(attackers) >= 3


TRIGGERS = {t.name: t for t in (Every, Oracle, Critical, Surprise, Hidden, Unsettled, Capture, Men, Attacks, Questions, Network, Random, Policy, MaiaValue, Rule)}


def make_trigger(name: str, threshold: float = 0.0) -> Trigger:
    try:
        return TRIGGERS[name](threshold)
    except KeyError:
        raise ValueError(f"unknown trigger {name!r}; choose from {sorted(TRIGGERS)}") from None
