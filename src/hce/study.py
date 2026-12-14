"""How well a design chooses between the player's candidates, without playing games.

    python -m hce.study WEIGHTS.json ... [--pattern medium] [--positions 3000] [--elo 1500]

Takes held-out positions where the player would calculate (own-sense trigger),
runs Max Calculation on each, and compares the choice with Stockfish's scores of
the candidates. Reported per design and margin:

    loss    expected score lost against the best candidate, in points per 100 moves
            (a win is 1 point), averaged over the moves intuition might have played
    best    share of choices within 10 centipawns of the best candidate

A quick guide to which designs deserve matches; strength claims come from matches.
The intuition model's answers are cached in results/cache, so repeats are fast.
"""

from __future__ import annotations

import argparse
import json
import os
import queue
import sys
import threading
from concurrent.futures import ProcessPoolExecutor

import chess
import numpy as np

from .calc import MaxCalculation, Settings, pattern_seconds
from .config import RESULTS, ROOT
from .cost import Ledger
from .data import SPLITS, pack, unpack
from .evaluators import make_evaluator
from .io import atomic_write_text
from .timing import calc_cfg
from .train import MISSING, UNSURE, train_cfg

MARGINS = (0, 10, 20, 30, 40, 50, 60, 80, 100, 130, 160, 200, 300)


def board_of(row: np.ndarray) -> chess.Board:
    codes, white = unpack(row[None])
    b = chess.Board.empty()
    for sq, c in enumerate(codes[0].tolist()):
        if c:
            b.set_piece_at(sq, chess.Piece((c - 1) % 6 + 1, c <= 6))
    b.turn = bool(white[0])
    return b


def positions(n: int, elo: int, split: str = "val") -> list[tuple[str, dict[bytes, int]]]:
    """(FEN, {packed position after a candidate: Stockfish's score for the mover})."""
    out = []
    for f in sorted((ROOT / "data/phase1").glob("lichess_*.npz")):
        z = np.load(f)
        ok = (z["split"] == SPLITS.index(split)) & (z["rating"] == elo) & (z["policy"][:, 0] < UNSURE)
        root, after, score = z["root"][ok], z["after"][ok], z["score"][ok]
        for i in range(len(root)):
            got = {after[i, j].tobytes(): int(score[i, j]) for j in range(3) if score[i, j] != MISSING}
            if len(got) == 3:
                out.append((board_of(root[i]).fen(), got))
        if len(out) >= n:
            break
    return out[:n]


class Cache:
    """The intuition model's likeliest moves, by position (no history)."""

    def __init__(self, elo: int):
        self.elo, self.file = elo, RESULTS / "cache" / f"intuition-{elo}.json"
        self.d = json.loads(self.file.read_text()) if self.file.exists() else {}

    def fill(self, fens: list[str]) -> None:
        todo = sorted(set(fens) - self.d.keys())
        if not todo:
            return
        from .serving import SharedMaia, maia_server
        q: queue.Queue = queue.Queue()
        for f in todo:
            q.put(f)

        def work():
            m = SharedMaia(os.environ["HCE_MAIA_SOCKET"], self.elo, 0)
            while True:
                try:
                    f = q.get_nowait()
                except queue.Empty:
                    return m.close()
                self.d[f] = m.query(chess.Board(f))[1]
        with maia_server("mps" if sys.platform == "darwin" else "cpu"):
            threads = [threading.Thread(target=work) for _ in range(64)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
        self.file.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_text(self.file, json.dumps(self.d))

    def fill_tree(self, roots: list[str], pattern) -> None:
        """Every position whose moves the pattern asks for."""
        level = roots
        for width in pattern:
            self.fill(level)
            after = []
            for f in level:
                for m, _ in self.d[f][:width]:
                    b = chess.Board(f)
                    b.push_uci(m)
                    if not b.is_game_over():
                        after.append(b.fen())
            level = after


CACHE: dict = {}


def _load(elo):
    CACHE.update(Cache(elo).d)


def judge(args) -> dict:
    """Max Calculation on a share of the positions: candidate scores and costs."""
    spec, rows, pattern, settings = args
    ev, out = make_evaluator(spec), []
    for fen, scores in rows:
        board = chess.Board(fen)

        def propose(line):
            b = board.copy()
            for m in line:
                b.push(m)
            return [(chess.Move.from_uci(m), p) for m, p in CACHE[b.fen()]]
        cands = propose([])[:3]
        truth = []
        for m, _ in cands:
            b = board.copy()
            b.push(m)
            truth.append(scores.get(pack(b)))
        if None in truth:  # the model without history proposes another move
            continue
        moves = [m for m, _ in cands]
        # Scores come from the whole tree, costs from working as a human would.
        res = MaxCalculation(ev, propose, Settings(**settings | {"prune": False}), Ledger()).run(
            board, moves, moves[0], (3, *pattern[1:]))
        ledger = Ledger()
        ledger.charge({"propose_candidates": 1})
        MaxCalculation(ev, propose, Settings(**settings), ledger).run(board, moves, moves[0], pattern)
        out.append((truth, [p for _, p in cands], [res.scores[m] for m, _ in cands], ledger.seconds, ledger.max_held))
    return out


def summary(rows: list, margin: float | None, width: int = 3) -> dict:
    """Averages over the moves intuition might have played; margin None is intuition
    alone. A pattern narrower than three compares the intuitive move with the
    likeliest others."""
    scale, loss, best = train_cfg()["wdl_scale"], [], []
    for truth, p, got, *_ in rows:
        win = [1 / (1 + np.exp(-t / scale)) for t in truth]
        for i, q in enumerate(p):
            pool = list(range(width)) if i < width else [*range(width - 1), i]
            top = max(pool, key=lambda k: got[k])
            j = i if margin is None or got[top] - got[i] <= margin else top
            w = q / sum(p)
            loss.append(w * (max(win) - win[j]))
            best.append(w * (max(truth) - truth[j] <= 10))
    return {"loss": round(100 * sum(loss) / len(rows), 3), "best": round(sum(best) / len(rows), 4)}


def study(specs: list[str], pattern: tuple[int, ...], n: int, elo: int, settings: dict | None = None, pool=None) -> dict:
    rows = positions(n, elo)
    out = {}
    with ProcessPoolExecutor(7, initializer=_load, initargs=(elo,)) as ex:
        for spec in specs:
            got = [r for part in ex.map(judge, [(spec, rows[i::28], pattern, settings or {}) for i in range(28)]) for r in part]
            table = {m: summary(got, m, pattern[0]) for m in MARGINS}
            m = min(MARGINS, key=lambda x: table[x]["loss"])
            out[spec] = {"positions": len(got), "intuition": summary(got, None), "margin 0": table[0], "best margin": m,
                         **table[m], "planned minutes": round(pattern_seconds(pattern, make_evaluator(spec)) / 60 + 0.5, 1),
                         "minutes": round(sum(r[3] for r in got) / 60 / len(got), 1),
                         "held median": float(np.median([r[4] for r in got])), "held max": max(r[4] for r in got)}
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("weights", nargs="+")
    ap.add_argument("--pattern", default="medium")
    ap.add_argument("--positions", type=int, default=3000)
    ap.add_argument("--elo", type=int, default=1500)
    ap.add_argument("--settings", type=json.loads, default={})
    a = ap.parse_args()
    pattern = tuple(calc_cfg()["patterns"].get(a.pattern) or map(int, a.pattern.split("x")))
    Cache(a.elo).fill_tree([f for f, _ in positions(a.positions, a.elo)], pattern)
    for spec, row in study(a.weights, pattern, a.positions, a.elo, a.settings).items():
        print(spec, json.dumps(row), flush=True)


if __name__ == "__main__":
    main()
