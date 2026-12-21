"""Positional features for the Phase 2 evaluator, countable by a person.

`side(own, enemy, moving)` returns the counts for one side, seen from its own side
of the board. A position's features are White's counts minus Black's. The code
works on bitboards held either in Python integers (one position, in play) or in
NumPy uint64 arrays (millions of positions, in training), so both use the same
definitions. hce.manual states them in words and hce.interpret checks the words.
"""

from __future__ import annotations

import chess
import numpy as np

FULL = 0xFFFF_FFFF_FFFF_FFFF
A, H = chess.BB_FILE_A, chess.BB_FILE_H
NOT_A, NOT_H = FULL ^ A, FULL ^ H
LIGHT, DARK = chess.BB_LIGHT_SQUARES, chess.BB_DARK_SQUARES
P, N, B, R, Q, K = range(6)
MINOR_TO_QUEEN = ("knight", "bishop", "rook", "queen")

# Squares a piece can move to, in steps: the table entry is min(count // step, last).
MOBILITY = {"knight": (1, 8), "bishop": (2, 7), "rook": (2, 8), "queen": (4, 7)}


def _steps(name):
    step, size = MOBILITY[name]
    out = []
    for i in range(size):
        lo, hi = i * step, i * step + step - 1
        out.append(f"{name}: {lo}+" if i == size - 1 else f"{name}: {lo}" if lo == hi else f"{name}: {lo}-{hi}")
    return out


GROUPS: dict[str, list[str]] = {
    "mobility": [x for n in MOBILITY for x in _steps(n)],
    "pawns": [f"passed, rank {r}" for r in range(2, 8)] + [f"connected, rank {r}" for r in range(2, 8)]
             + ["isolated", "doubled", "backward"],
    "king": ["no shield pawns", "1 shield pawn", "2 shield pawns", "open file", "half-open file",
             "near storm pawn", "far storm pawn", "1 attacker", "2 attackers", "3 attackers", "4+ attackers"],
    "threats": [f"{p} in danger, {who}" for who in ("to move", "waiting")
                for p in ("pawn", "knight", "bishop", "rook", "queen")],
    "specifics": ["bishop pair", "rook on open file", "rook on half-open file", "rook on rank 7",
                  "knight outpost", "pawn on own bishop's colour", "minor piece guarded by pawn"],
    "tempo": ["to move"],
}
NAMES = [(g, n) for g, ns in GROUPS.items() for n in ns]
SIZE = len(NAMES)
SLICE: dict[str, slice] = {}
for _g, _ns in GROUPS.items():
    _at = sum(s.stop - s.start for s in SLICE.values())
    SLICE[_g] = slice(_at, _at + len(_ns))


def count(x):
    return x.bit_count() if isinstance(x, int) else np.bitwise_count(x)


def flip(x):
    """The board seen from the other side: ranks reversed."""
    return chess.flip_vertical(x) if isinstance(x, int) else x.byteswap()


def some(x):
    return x != 0 if isinstance(x, int) else x.any()


def is_set(x):
    """1 where x holds any square, else 0."""
    return int(x != 0) if isinstance(x, int) else (x != 0).astype(np.uint8)


def up(x):
    """Every square on or ahead of x, file by file."""
    x = x | (x << 8) & FULL
    x = x | (x << 16) & FULL
    return x | (x << 32) & FULL


def down(x):
    x = x | x >> 8
    x = x | x >> 16
    return x | x >> 32


def files(x):
    return up(x) | down(x)


def beside(x):
    """The squares left and right of x."""
    return (x << 1) & NOT_A | (x >> 1) & NOT_H


def king_moves(x):
    row = x | beside(x)
    return (row | (row << 8) & FULL | row >> 8) & ~x & FULL


def knight_moves(x):
    one, two = beside(x), (x << 2) & 0xFCFC_FCFC_FCFC_FCFC | (x >> 2) & 0x3F3F_3F3F_3F3F_3F3F
    return (one << 16) & FULL | one >> 16 | (two << 8) & FULL | two >> 8


def _ray(x, empty, shift, mask):
    """Squares attacked along one direction, stopping at the first piece."""
    e = empty & mask
    if shift > 0:
        for s in (shift, 2 * shift, 4 * shift):
            x = x | e & (x << s)
            e = e & (e << s)
        return (x << shift) & mask
    for s in (-shift, -2 * shift, -4 * shift):
        x = x | e & (x >> s)
        e = e & (e >> s)
    return (x >> -shift) & mask


def rook_moves(x, empty):
    return _ray(x, empty, 8, FULL) | _ray(x, empty, -8, FULL) | _ray(x, empty, 1, NOT_A) | _ray(x, empty, -1, NOT_H)


def bishop_moves(x, empty):
    return _ray(x, empty, 9, NOT_A) | _ray(x, empty, 7, NOT_H) | _ray(x, empty, -7, NOT_A) | _ray(x, empty, -9, NOT_H)


def pieces_of(x):
    """Split a set into single pieces (in arrays: one per position at a time)."""
    while some(x):
        one = x & (~x + 1) & FULL
        yield one
        x = x ^ one


class _Attacks:
    """What one side attacks; `up_board` says which way its pawns go."""

    def __init__(self, s, empty, up_board):
        self.pawn = (((s[P] << 7) & NOT_H | (s[P] << 9) & NOT_A) & FULL if up_board
                     else (s[P] >> 9) & NOT_H | (s[P] >> 7) & NOT_A)
        moves = (knight_moves, lambda x: bishop_moves(x, empty), lambda x: rook_moves(x, empty),
                 lambda x: bishop_moves(x, empty) | rook_moves(x, empty))
        # (piece type, the piece, squares it attacks)
        self.each = [(t, one, moves[t - 1](one)) for t in (N, B, R, Q) for one in pieces_of(s[t])]
        self.by = [self.pawn, 0, 0, 0, 0, king_moves(s[K])]
        for t, _, a in self.each:
            self.by[t] = self.by[t] | a
        self.all = self.by[P] | self.by[N] | self.by[B] | self.by[R] | self.by[Q] | self.by[K]


def side(own, enemy, moving) -> list:
    """Counts for the side whose pawns go up the board. `own` and `enemy` are six
    bitboards (pawn to king), `moving` is 1 if that side is to move, else 0."""
    mine = own[P] | own[N] | own[B] | own[R] | own[Q] | own[K]
    empty = ~(mine | enemy[P] | enemy[N] | enemy[B] | enemy[R] | enemy[Q] | enemy[K]) & FULL
    us, them = _Attacks(own, empty, True), _Attacks(enemy, empty, False)
    out = []

    # Mobility: moves of each piece to squares not held by its own side and not
    # guarded by an enemy pawn.
    ok = ~(mine | them.pawn) & FULL
    for t, name in zip((N, B, R, Q), MINOR_TO_QUEEN):
        step, size = MOBILITY[name]
        table = [0] * size
        for tt, one, a in us.each:
            if tt == t:
                c, there = count(a & ok) // step, is_set(one)
                for i in range(size):
                    table[i] = table[i] + there * ((c >= i) if i == size - 1 else (c == i))
        out += table

    pawns, foes = own[P], enemy[P]
    passed = pawns & ~down((foes | beside(foes)) >> 8)
    connected = pawns & (us.pawn | beside(pawns))
    isolated = pawns & ~beside(files(pawns))
    out += [count(passed & chess.BB_RANKS[r]) for r in range(1, 7)]
    out += [count(connected & chess.BB_RANKS[r]) for r in range(1, 7)]
    out += [count(isolated), count(pawns & down(pawns >> 8)),
            count(pawns & ~isolated & ~beside(up(pawns)) & them.pawn >> 8)]

    row = own[K] | beside(own[K])  # the king's file and its neighbours
    ahead = [(row << 8 * i) & FULL for i in range(5)]
    shield = count(pawns & (ahead[1] | ahead[2]))
    out += [(shield == i) * 1 for i in range(3)]
    out += [count(row & ~files(pawns | foes)), count(row & ~files(pawns) & files(foes)),
            count(foes & (ahead[1] | ahead[2])), count(foes & (ahead[3] | ahead[4]))]
    zone = own[K] | king_moves(own[K])
    attackers = sum(is_set(a & zone) for _, _, a in them.each)
    out += [(attackers == i) * 1 for i in range(1, 4)] + [(attackers >= 4) * 1]

    # In danger: attacked by a cheaper piece, or attacked and not defended.
    loose = them.all & ~us.all
    minor = them.by[N] | them.by[B]
    danger = [count(own[P] & loose), count(own[N] & (loose | them.pawn)), count(own[B] & (loose | them.pawn)),
              count(own[R] & (loose | them.pawn | minor)), count(own[Q] & (loose | them.pawn | minor | them.by[R]))]
    out += [d * moving for d in danger] + [d * (1 - moving) for d in danger]

    bishops = own[B]
    out += [(count(bishops) >= 2) * 1, count(own[R] & ~files(pawns | foes)), count(own[R] & ~files(pawns) & files(foes)),
            count(own[R] & chess.BB_RANK_7),
            count(own[N] & us.pawn & (chess.BB_RANK_4 | chess.BB_RANK_5 | chess.BB_RANK_6) & ~down(them.pawn)),
            count(bishops & LIGHT) * count(pawns & LIGHT) + count(bishops & DARK) * count(pawns & DARK),
            count((own[N] | bishops) & us.pawn)]
    return out + [moving]


def both_sides(board: chess.Board) -> tuple[list[int], list[int]]:
    """(White's counts, Black's counts) for one position."""
    kinds = (board.pawns, board.knights, board.bishops, board.rooks, board.queens, board.kings)
    white, black = ([k & board.occupied_co[c] for k in kinds] for c in (chess.WHITE, chess.BLACK))
    return (side(white, black, int(board.turn)),
            side([flip(x) for x in black], [flip(x) for x in white], int(not board.turn)))


def matrix(codes: np.ndarray, white_to_move: np.ndarray) -> np.ndarray:
    """White's counts minus Black's, int8 [n, SIZE], from hce.data.unpack's output."""
    boards = [np.packbits(codes == c, axis=1, bitorder="little").view("<u8")[:, 0] for c in range(1, 13)]
    white, black, turn = boards[:6], boards[6:], white_to_move.astype(np.uint8)
    out = np.zeros((len(codes), SIZE), np.int8)
    for i, x in enumerate(side(white, black, turn)):
        out[:, i] = x
    for i, x in enumerate(side([flip(x) for x in black], [flip(x) for x in white], 1 - turn)):
        out[:, i] -= np.asarray(x).astype(np.int8)
    return out
