"""Turing's 1948-52 paper machine ("Turochamp"), reconstructed as a UCI engine.

From Turing's chapter "Digital computers applied to games" (in Bowden, ed.,
Faster than Thought, 1953). He executed it by hand at over half an hour per move
and lost to Alick Glennie in 29 moves. It is the historical anchor for a
human-executed algorithm.

Rules as published, with the interpretations noted:
  * Material values P 1, N 3, B 3.5, R 5, Q 10. A position's value is the ratio
    of the mover's material to the opponent's (mate counts as decisive).
  * Every move is considered at the first two plies. After that only
    "considerable" moves: recaptures, captures of undefended pieces, captures of
    a more valuable piece by a less valuable one, and moves giving mate. A
    position with no considerable move is "dead" and is valued by material.
    There is no stand-pat option, as in the original.
  * Minimax on the material ratio; ties between root moves are broken by the
    position-play value of the position after the move.
  * Position-play value (for the side that just moved): for Q, R, B, N, the
    square root of the number of moves each can make (a capture counts twice),
    +1 if defended once, +1.5 if defended at least twice; for the king, the
    square root of its moves, minus the square root of the moves a queen would
    have on its square; +1 if castling is still possible, +1 more if it is
    possible next move, +1 for having castled; for pawns, +0.2 per rank advanced
    and +0.3 if defended by a piece other than a pawn; +1 for threatening mate,
    +0.5 for giving check.
  Extensions are capped at 12 plies so the search always terminates.
"""

from __future__ import annotations

import math
import sys

import chess

VALUES = {chess.PAWN: 1.0, chess.KNIGHT: 3.0, chess.BISHOP: 3.5, chess.ROOK: 5.0, chess.QUEEN: 10.0,
          chess.KING: 0.0}
MATE = 1000.0
MAX_PLY = 12


def material(board: chess.Board, color: bool) -> float:
    return sum(VALUES[p.piece_type] for p in board.piece_map().values() if p.color == color)


def ratio(board: chess.Board, pov: bool) -> float:
    if board.is_checkmate():
        return -MATE if board.turn == pov else MATE
    if board.is_stalemate() or board.is_insufficient_material():
        return 1.0
    return material(board, pov) / max(material(board, not pov), 0.5)


def considerable(board: chess.Board) -> list[chess.Move]:
    out = []
    last = board.peek() if board.move_stack else None
    last_capture_sq = None
    if last is not None:
        board.pop()
        if board.is_capture(last):
            last_capture_sq = last.to_square
        board.push(last)
    for m in board.legal_moves:
        if board.is_capture(m):
            victim_sq = m.to_square if not board.is_en_passant(m) else m.to_square ^ 8
            victim = board.piece_type_at(victim_sq)
            mover = board.piece_type_at(m.from_square)
            if (m.to_square == last_capture_sq
                    or not board.attackers(not board.turn, victim_sq)
                    or VALUES[victim] > VALUES[mover]):
                out.append(m)
                continue
        board.push(m)
        mate = board.is_checkmate()
        board.pop()
        if mate:
            out.append(m)
    return out


def search(board: chess.Board, ply: int, pov: bool) -> float:
    if board.is_game_over():
        return ratio(board, pov)
    moves = list(board.legal_moves) if ply < 2 else considerable(board)
    if not moves or ply >= MAX_PLY:
        return ratio(board, pov)
    vals = []
    for m in moves:
        board.push(m)
        vals.append(search(board, ply + 1, pov))
        board.pop()
    return max(vals) if board.turn == pov else min(vals)


def _mobility(board: chess.Board, sq: int) -> float:
    color = board.color_at(sq)
    n = 0
    for m in board.legal_moves if board.turn == color else ():
        if m.from_square == sq:
            n += 2 if board.is_capture(m) else 1
    return math.sqrt(n)


def position_play(board: chess.Board, side: bool) -> float:
    """Value for `side`, which has just moved (the opponent is to move)."""
    b = board.copy(stack=True)
    gives_check = b.is_check()
    # Mobility is counted as if it were `side`'s turn.
    b.turn = side
    score = 0.0
    for sq, piece in b.piece_map().items():
        if piece.color != side:
            continue
        pt = piece.piece_type
        if pt in (chess.QUEEN, chess.ROOK, chess.BISHOP, chess.KNIGHT):
            score += _mobility(b, sq)
            defenders = len(b.attackers(side, sq))
            score += 1.5 if defenders >= 2 else 1.0 if defenders == 1 else 0.0
        elif pt == chess.KING:
            score += _mobility(b, sq)
            q = chess.Board(None)
            q.set_piece_at(sq, chess.Piece(chess.QUEEN, side))
            for s2, p2 in b.piece_map().items():
                if s2 != sq:
                    q.set_piece_at(s2, p2)
            score -= math.sqrt(len(q.attacks(sq) & ~q.occupied_co[side]))
        elif pt == chess.PAWN:
            score += 0.2 * (chess.square_rank(sq) - 1 if side == chess.WHITE else 6 - chess.square_rank(sq))
            if any(b.piece_type_at(a) != chess.PAWN for a in b.attackers(side, sq)):
                score += 0.3
    if b.has_castling_rights(side):
        score += 1.0
        if any(b.is_castling(m) for m in b.legal_moves):
            score += 1.0
    if any(b.is_castling(m) for m in board.move_stack[-1:]) if board.move_stack else False:
        score += 1.0
    if gives_check:
        score += 0.5
    # Threat of mate: some move would mate if it were our turn again.
    for m in list(b.legal_moves):
        b.push(m)
        if b.is_checkmate():
            score += 1.0
            b.pop()
            break
        b.pop()
    return score


def choose(board: chess.Board) -> chess.Move:
    pov = board.turn
    best, best_key = None, None
    for m in board.legal_moves:
        board.push(m)
        key = (search(board, 1, pov), position_play(board, pov))
        board.pop()
        if best_key is None or key > best_key:
            best, best_key = m, key
    return best


def main() -> None:
    board = chess.Board()
    for raw in sys.stdin:
        line = raw.strip()
        if line == "uci":
            print("id name Turochamp (reconstruction)\nuciok", flush=True)
        elif line == "isready":
            print("readyok", flush=True)
        elif line == "ucinewgame":
            board = chess.Board()
        elif line.startswith("position"):
            t = line.split()
            board, i = (chess.Board(), 2) if t[1] == "startpos" else (chess.Board(" ".join(t[2:8])), 8)
            if i < len(t) and t[i] == "moves":
                for mv in t[i + 1:]:
                    board.push_uci(mv)
        elif line.startswith("go"):
            print(f"bestmove {choose(board).uci()}", flush=True)
        elif line == "quit":
            break


if __name__ == "__main__":
    main()
