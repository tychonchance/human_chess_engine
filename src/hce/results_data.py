"""Positions with game results, from matches already played: the data for tuning on
results alone ("Texel-style"), which the plan compares with learning from
Stockfish's scores.

    python -m hce.results_data RUN ...        # writes data/results/results.npz

Takes one position in every EVERY plies after the opening book, from games that
ended normally. Splits are by opening, so a game pair never straddles two splits,
and repeated positions are dropped.
"""

from __future__ import annotations

import hashlib
import sys
from concurrent.futures import ProcessPoolExecutor

import chess.pgn
import numpy as np

from .config import RAW, ROOT
from .data import key, pack

FILE = ROOT / "data/results/results.npz"
EVERY, POINTS = 5, {"1-0": 1.0, "1/2-1/2": 0.5, "0-1": 0.0}


def read(pgn) -> list[tuple[bytes, float, int]]:
    """(packed position, result for White, split: 0 train, 1 held out)."""
    out = []
    with pgn.open() as f:
        while game := chess.pgn.read_game(f):
            if game.headers.get("Result") not in POINTS or game.headers.get("Termination") == "time forfeit":
                continue
            moves = [n for n in game.mainline()]
            book = " ".join(n.move.uci() for n in moves[:16])
            h = int.from_bytes(hashlib.blake2b(book.encode(), digest_size=4).digest(), "little")
            for n in moves[16 + h % EVERY::EVERY]:
                out.append((pack(n.board()), POINTS[game.headers["Result"]], h % 20 == 0))
    return out


def main(runs: list[str]) -> None:
    files = [f for run in runs for f in sorted((RAW / run).glob("*/chunk_*.pgn"))]
    seen, rows = set(), []
    with ProcessPoolExecutor() as ex:
        for part in ex.map(read, files, chunksize=4):
            for packed, result, held in part:
                if (k := key(packed)) not in seen:
                    seen.add(k)
                    rows.append((packed, result, held))
    FILE.parent.mkdir(parents=True, exist_ok=True)
    np.savez(FILE, root=np.array([np.frombuffer(r[0], np.uint8) for r in rows]),
             result=np.array([r[1] for r in rows], np.float32), split=np.array([r[2] for r in rows], np.uint8))
    print(f"{len(rows)} positions from {len(files)} files")


if __name__ == "__main__":
    main(sys.argv[1:])
