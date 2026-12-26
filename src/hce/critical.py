"""Critical positions: how often they occur, and what a perfect warning could save.

    python -m hce.critical            # labels data/critical/val.npz once, then prints the tables

A position is critical when Stockfish's best move beats its second best, over all
legal moves, by a margin in expected score (Tycho's definition: the right move
creates a big advantage, or only one move avoids becoming worse). "Saved" is
expected score per game of 40 moves, against the player's own moves, when the
player answers a warning with the intuition model's favourite move, or with the
best of the three candidates. These are estimates; strength claims need matches.
"""

from __future__ import annotations

import re
import subprocess
from concurrent.futures import ProcessPoolExecutor

import chess
import numpy as np

from .config import ROOT, path
from .data import SPLITS, _save
from .moves_data import board_of
from .train import MISSING, train_cfg

FILE, NODES, MOVES = ROOT / "data/critical/val.npz", 60_000, 40
TAKE = ((1500, 6000), (2200, 3000), (2600, 3000))


def win(cp) -> np.ndarray:
    return 1 / (1 + np.exp(-np.clip(np.asarray(cp, float), -3000, 3000) / train_cfg()["wdl_scale"]))


def label(roots) -> list[tuple]:
    """(best score, second best, legal moves, whether the best move captures) per packed position."""
    return [r[:4] for r in leads([board_of(row) for row in roots])]


def leads(boards) -> list[tuple]:
    """The same per board, and the best move."""
    p = subprocess.Popen([str(path("stockfish"))], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1)
    p.stdin.write("setoption name MultiPV value 2\n")
    out = []
    for b in boards:
        got = {}
        p.stdin.write(f"position fen {b.fen()}\ngo nodes {NODES}\n")
        p.stdin.flush()
        while not (line := p.stdout.readline()).startswith("bestmove"):
            if m := re.search(r"multipv (\d) score (cp|mate) (-?\d+).* pv (\S+)", line):
                got[int(m[1])] = (int(m[3]) if m[2] == "cp" else 3000 if int(m[3]) > 0 else -3000, m[4])
        out.append((got[1][0], got.get(2, got[1])[0], b.legal_moves.count(), b.is_capture(chess.Move.from_uci(got[1][1])), got[1][1]))
    p.stdin.write("quit\n")
    p.stdin.flush()
    return out


def build() -> None:
    parts = []
    for f in sorted((ROOT / "data/phase1").glob("lichess_*.npz")):
        z = np.load(f)
        k = (z["split"] == SPLITS.index("val")) & (z["score"] != MISSING).all(1)
        parts.append({x: z[x][k] for x in ("root", "score", "policy", "rating")})
    d = {x: np.concatenate([p[x] for p in parts]) for x in parts[0]}
    keep = np.concatenate([np.flatnonzero(d["rating"] == e)[:n] for e, n in TAKE])
    d, sf = {k: v[keep] for k, v in d.items()}, np.zeros((len(keep), 4), int)
    with ProcessPoolExecutor(6) as ex:
        for i, r in enumerate(ex.map(label, [d["root"][i::48] for i in range(48)])):
            sf[i::48] = r
    FILE.parent.mkdir(parents=True, exist_ok=True)
    _save(FILE, sf=sf, **d)


def main() -> None:
    if not FILE.exists():
        build()
    z = np.load(FILE)
    sf, score, policy = z["sf"], win(z["score"]), z["policy"]
    gap = np.where(sf[:, 2] > 1, win(sf[:, 0]) - win(sf[:, 1]), 0)
    loss = np.maximum(win(sf[:, 0]), score.max(1))[:, None] - score
    own = (loss * policy).sum(1) / policy.sum(1)
    saved = {"favourite": own - loss[:, 0], "best of three": own - loss.min(1)}
    for elo, _ in TAKE:
        k = z["rating"] == elo
        n = k.sum() / MOVES  # games' worth of positions
        print(f"\n{elo}: {k.sum()} positions. Every move: " + ", ".join(f"{a} saves {v[k].sum() / n:.2f}" for a, v in saved.items()))
        for t in (.05, .1, .15, .2, .25, .3, .4):
            c = k & (gap >= t)
            print(f"  gap {t:.2f}: {c.sum() / n:4.1f} a game, favourite already right {(loss[c, 0] < .02).mean():.0%}, best move captures "
                  f"{sf[c, 3].mean():.0%}, holds {own[c].sum() / own[k].sum():.0%} of the loss, " + ", ".join(f"{a} saves {v[c].sum() / n:.2f}" for a, v in saved.items()))
        rows = np.flatnonzero(k)
        for each in (2.5, 5, 10):
            for name, signal in (("critical", gap), ("critical and the player is unsure", gap * (1 - policy[:, 0])), ("the player is unsure", -policy[:, 0])):
                s = rows[np.argsort(-signal[rows], kind="stable")[:round(each * n)]]
                print(f"  {each} warnings, {name}: " + ", ".join(f"{a} saves {v[s].sum() / n:.2f}" for a, v in saved.items()))


if __name__ == "__main__":
    main()
