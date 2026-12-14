"""Settling captures at the end of a line by counting pieces, as a person would.

`swap(board, square)` counts out the captures on one square: both sides take with
their cheapest piece, and either may stop. `winning(board)` is the capture that
wins the most that way. `settle(board)` plays such captures, in turn, until the
side to move has none, so that the evaluator scores a quiet position.

Pieces count 1, 3, 3, 5 and 9. Only legal captures count, so pins are respected.
"""

from __future__ import annotations

import chess

WORTH = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9, chess.KING: 100}
LONGEST = 8  # captures followed at most


def cheapest(board: chess.Board, square: int) -> chess.Move | None:
    """The capture on `square` with the cheapest piece; promotions make a queen."""
    moves = [m for m in board.generate_legal_captures(to_mask=chess.BB_SQUARES[square])
             if m.promotion in (None, chess.QUEEN) and not board.is_en_passant(m)]
    return min(moves, key=lambda m: (WORTH[board.piece_type_at(m.from_square)], m.from_square), default=None)


def swap(board: chess.Board, square: int) -> int:
    """Pawns' worth of material the side to move wins by capturing on `square`."""
    m = cheapest(board, square)
    if m is None:
        return 0
    gain = WORTH[board.piece_type_at(square)] + (WORTH[chess.QUEEN] - 1 if m.promotion else 0)
    board.push(m)
    gain -= swap(board, square)
    board.pop()
    return max(0, gain)


def winning(board: chess.Board) -> tuple[chess.Move | None, int]:
    """(the capture that wins most, or None; how many squares had to be counted
    out). Equal gains: take the dearer piece, then the first square from a1."""
    best, gain, counted = None, (0, 0), 0
    enemy = board.occupied_co[not board.turn] & ~board.kings
    for sq in chess.scan_forward(enemy):
        if not board.attackers_mask(board.turn, sq):
            continue
        counted += 1
        g = swap(board, sq)
        if g and (g, WORTH[board.piece_type_at(sq)]) > gain:
            best, gain = cheapest(board, sq), (g, WORTH[board.piece_type_at(sq)])
    return best, counted


def settle(board: chess.Board) -> list[tuple[chess.Move | None, int]]:
    """Each step of `winning` until it finds nothing; the board is left unchanged."""
    b, steps = board.copy(stack=False), []
    while len(steps) < LONGEST:
        m, counted = winning(b)
        steps.append((m, counted))
        if m is None:
            break
        b.push(m)
    return steps
