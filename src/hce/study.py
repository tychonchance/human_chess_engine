"""How well a design chooses between the player's candidates, without playing games.

    python -m hce.study WEIGHTS.json ... [--pattern medium] [--positions 3000] [--elo 1500]

Takes held-out positions where the player would calculate (own-sense trigger),
runs Max Calculation on each, and compares the choice with Stockfish's scores of
the candidates. Reported per design (see `summary`): expected score lost against
the best candidate, in points per 100 moves (a win is 1 point).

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
from .evaluators import make_evaluator
from .io import atomic_write_text, read_jsonl
from .timing import calc_cfg
from .train import train_cfg

ORDERS = [(a, b) for a in (0, 10, 20, 30, 45, 60, 80, 110, 150) for b in (0, 10, 20, 30, 45, 60, 80, 110, 150, 200) if b >= a]


def positions(n: int, elo: int, deep: bool = False) -> list[dict]:
    """Held-out positions where the player would calculate: {fen, top, scores,
    replies}, the last the five likeliest after each candidate (hce.data.pack_tree).
    Deep ones also have the player's three likeliest answers (1500 only)."""
    out = []
    for f in sorted((ROOT / "data/phase2").glob(f"{'deep' if deep else 'calc'}_*.val.jsonl")):
        out += [r for r in read_jsonl(f) if r["rating"] == elo]
        if len(out) >= n:
            break
    return out[:n]


def stored(pattern, elo: int) -> bool:
    """Whether the deep files hold every move the pattern asks for."""
    return len(pattern) == 3 and max(pattern[1:]) <= 3 and elo == 1500


class Cache:
    """The intuition model's likeliest moves by position (no history), for lines
    longer than a candidate and a reply."""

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

    def fill_tree(self, rows: list[dict], pattern) -> None:
        """Every position after a candidate and a reply, and on from there."""
        level = []
        for r in rows:
            for (m, _), replies in zip(r["top"], r["replies"]):
                for x, _ in replies[:pattern[1]]:
                    level.append((r["fen"], m, x))
        level = [fen_after(*line) for line in level]
        for width in pattern[2:]:
            level = [f for f in level if f]
            self.fill(level)
            level = [fen_after(f, m) for f in level for m, _ in self.d[f][:width]]


def fen_after(fen: str, *moves: str) -> str | None:
    b = chess.Board(fen)
    for m in moves:
        b.push_uci(m)
    return None if b.is_game_over() else b.fen()


CACHE: dict = {}


def _load(elo):
    if elo:
        CACHE.update(Cache(elo).d)


def judge(args) -> dict:
    """Max Calculation on a share of the positions: candidate scores and costs."""
    spec, rows, pattern, settings = args
    ev, out = make_evaluator(spec), []
    positional = make_evaluator(settings["positional"]) if "positional" in settings else None
    settings = {k: v for k, v in settings.items() if k != "positional"}
    for r in rows:
        board, names = chess.Board(r["fen"]), [m for m, _ in r["top"]]

        def propose(line):
            if len(line) == 1:
                top = r["replies"][names.index(line[0].uci())]
            elif len(line) == 2 and "answers" in r:
                top = r["answers"][f"{line[0].uci()} {line[1].uci()}"]
            else:
                top = CACHE[fen_after(r["fen"], *(m.uci() for m in line))]
            return [(chess.Move.from_uci(m), p) for m, p in top]
        moves = [chess.Move.from_uci(m) for m in names]
        # Scores come from the whole tree, costs from working as a human would.
        res = MaxCalculation(ev, propose, Settings(**settings | {"prune": False}), Ledger(), positional).run(
            board, moves, moves[0], (3, *pattern[1:]))
        ledger = Ledger()
        ledger.charge({"propose_candidates": 1})
        MaxCalculation(ev, propose, Settings(**settings), ledger, positional).run(board, moves, moves[0], pattern)
        out.append((r["scores"], [p for _, p in r["top"]], [res.scores[m] for m in moves], ledger.seconds, ledger.max_held))
    return out


def lost(rows: list) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(points per 100 moves each candidate gives away, probabilities, scores got)."""
    truth, p, got = (np.array([r[i] for r in rows], float) for i in range(3))
    win = 1 / (1 + np.exp(-truth / train_cfg()["wdl_scale"]))
    return 100 * (win.max(1, keepdims=True) - win), p / p.sum(1, keepdims=True), got


def choose(got: np.ndarray, order: tuple[int, int], width: int) -> np.ndarray:
    return (got - np.array([0, *order]))[:, :width].argmax(1)


def summary(rows: list, width: int) -> dict:
    """Points lost per 100 moves by intuition alone, by always playing the first
    candidate, by the best score, and by the best score when later candidates must
    beat the first by `order`. Each half of the positions is judged with the order
    that suits the other half, so the order is not fitted to its own test."""
    loss, p, got = lost(rows)
    n, first = np.arange(len(loss)), loss[:, 0]
    fit = {o: loss[n, choose(got, o, width)] for o in ORDERS}
    halves = [n % 2 == 0, n % 2 == 1]
    picks = [min(ORDERS, key=lambda o: fit[o][~h].mean()) for h in halves]
    ordered = np.where(halves[0], fit[picks[0]], fit[picks[1]])
    gain = first - ordered
    return {"intuition": round((loss * p).sum(1).mean(), 3), "first": round(first.mean(), 3),
            "best score": round(fit[0, 0].mean(), 3), "with order": round(ordered.mean(), 3),
            "gain over first": f"{gain.mean():.3f} ± {1.96 * gain.std() / len(gain) ** 0.5:.3f}",
            "order": "/".join(map(str, min(ORDERS, key=lambda o: fit[o].mean())))}


def study(specs: list[str], pattern: tuple[int, ...], n: int, elo: int, settings: dict | None = None) -> dict:
    rows, settings, out = positions(n, elo, stored(pattern, elo)), settings or {}, {}
    positional = make_evaluator(settings["positional"]) if "positional" in settings else None
    with ProcessPoolExecutor(7, initializer=_load, initargs=(elo if len(pattern) > 2 and not stored(pattern, elo) else None,)) as ex:
        for spec in specs:
            got = [r for part in ex.map(judge, [(spec, rows[i::28], pattern, settings) for i in range(28)]) for r in part]
            plan = pattern_seconds(pattern, make_evaluator(spec), 1.0, settings.get("captures", "recaptures"), positional)
            out[spec] = {"positions": len(got), **summary(got, pattern[0]), "planned minutes": round(plan / 60 + 0.5, 1),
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
    if len(pattern) > 2 and not stored(pattern, a.elo):
        Cache(a.elo).fill_tree(positions(a.positions, a.elo), pattern)
    for spec, row in study(a.weights, pattern, a.positions, a.elo, a.settings).items():
        print(spec, json.dumps(row), flush=True)


if __name__ == "__main__":
    main()
