"""Many moves from each Lichess position, scored by a short Stockfish search.

    python -m hce.moves_data [WORKERS]      # writes data/phase3/moves_NNNN.npz

The Phase 1 data scores only each position's three likeliest moves, too few to
train networks much larger than Max's. Here every training position contributes
up to MOVES of its legal moves, drawn at random, and Stockfish scores the position
after each with NODES nodes. One file per Phase 1 file, skipped when it exists, so
the run can stop and resume. Each file starts a new Stockfish and is reproducible.

after [n, MOVES, 33]   packed positions (zeros where a position has fewer moves)
score [n, MOVES]       centipawns for the player who moved, or MISSING
"""

from __future__ import annotations

import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import chess
import numpy as np

from .config import ROOT, path
from .data import SPLITS, _save, pack, unpack

MOVES, NODES, LIMIT, MISSING = 10, 800, 3000, -32768
OUT = ROOT / "data/phase3"


class Scorer:
    """Stockfish at a fixed number of nodes: centipawns for the side to move."""

    def __init__(self, nodes: int):
        self.p = subprocess.Popen([str(path("stockfish"))], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.nodes = nodes

    def __call__(self, fens: list[str]) -> list[int]:
        out = []
        for i in range(0, len(fens), 20):  # few enough that neither pipe fills up
            part = fens[i:i + 20]
            for f in part:
                self.p.stdin.write(f"position fen {f}\ngo nodes {self.nodes}\n")
                self.p.stdin.flush()
                score = 0
                while not (line := self.p.stdout.readline()).startswith("bestmove"):
                    if not line:
                        raise RuntimeError("Stockfish stopped")
                    if " score " in line:
                        kind, v = line.split(" score ")[1].split()[:2]
                        score = int(v) if kind == "cp" else LIMIT if int(v) > 0 else -LIMIT
                out.append(max(-LIMIT, min(LIMIT, score)))
        return out

    def close(self) -> None:
        self.p.stdin.write("quit\n")
        self.p.stdin.close()
        self.p.wait()


def board_of(row: np.ndarray) -> chess.Board:
    """The position, with castling rights inferred from home squares."""
    codes, white = unpack(row[None])
    b = chess.Board(None)
    for sq in np.flatnonzero(codes[0]):
        c = int(codes[0][sq])
        b.set_piece_at(int(sq), chess.Piece((c - 1) % 6 + 1, c <= 6))
    b.turn = bool(white[0])
    b.castling_rights = chess.BB_CORNERS
    b.castling_rights = b.clean_castling_rights()
    return b


def one(file: Path, limit: int | None = None) -> str:
    out = OUT / file.name.replace("lichess", "moves")
    if out.exists() and not limit:
        return f"{out.name} already there"
    z = np.load(file)
    roots = z["root"][z["split"] == SPLITS.index("train")][:limit]
    rng, scorer = np.random.default_rng(int(file.stem[-4:])), Scorer(NODES)
    after, score = np.zeros((len(roots), MOVES, 33), np.uint8), np.full((len(roots), MOVES), MISSING, np.int16)
    for i, row in enumerate(roots):
        b, todo = board_of(row), []
        moves = sorted(b.legal_moves, key=chess.Move.uci)
        for j, k in enumerate(rng.permutation(len(moves))[:MOVES]):
            b.push(moves[k])
            after[i, j] = np.frombuffer(pack(b), np.uint8)
            if b.is_checkmate():
                score[i, j] = LIMIT
            elif b.is_stalemate() or b.is_insufficient_material():
                score[i, j] = 0
            else:
                todo.append((j, b.fen()))
            b.pop()
        for (j, _), s in zip(todo, scorer([f for _, f in todo])):
            score[i, j] = -s
    scorer.close()
    if not limit:
        _save(out, after=after, score=score)
    return f"{out.name} {(score != MISSING).sum()} moves"


def main() -> None:
    files = sorted((ROOT / "data/phase1").glob("lichess_*.npz"))
    with ProcessPoolExecutor(int(sys.argv[1]) if len(sys.argv) > 1 else 6) as ex:
        for i, line in enumerate(ex.map(one, files)):
            print(i + 1, "of", len(files), line, flush=True)


if __name__ == "__main__":
    main()
