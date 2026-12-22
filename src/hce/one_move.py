"""Scoring only the position after one move, tested on every held-out position.

    python -m hce.one_move [WEIGHTS.json ...]

For each rating and network, points lost per 100 choices when

    crowd   the player starts from the intuition model's favourite, and the network
            must beat it by the best order rule (as in the matches);
    own     the player starts from a move drawn from the model's own odds, as
            intuition alone plays, and the network must beat it by a margin;
    rule    Deutsch's rule: play the first candidate that clears a threshold.

Orders and margins are fitted on one half of the positions and tested on the other;
the threshold is not, which favours it. Also Stockfish's own network with no search
(positions in check get a one-move search, as it has no static score for them).
"""

from __future__ import annotations

import re
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor

import chess
import numpy as np
import torch

from .config import path
from .data import pack
from .evaluators import make_evaluator
from .net import candidate_values, device, from_evaluator
from .study import judge, lost, positions, summary

MARGINS = (0, 20, 45, 80, 110, 150, 200, 300, 450)
NETS = ["weights/p3-max.json", *(f"data/trial/{n}.json" for n in ("p3-max-static", "p3-one-16", "p3-one-64", "p3-one-256", "p3-one-1024"))]


def ends(rows):
    """Packed positions after the candidates, how the game ended (1 mate, 2 stalemate),
    and whether any candidate gives check."""
    out = []
    for r in rows:
        b, after, end, check = chess.Board(r["fen"]), [], [], False
        for m, _ in r["top"]:
            c = b.copy(stack=False)
            c.push_uci(m)
            after.append(np.frombuffer(pack(c), np.uint8))
            end.append(1 if c.is_checkmate() else 2 if c.is_stalemate() else 0)
            check |= c.is_check()
        out.append((np.array(after), end, check))
    return out


def stockfish_net(rows):
    p = subprocess.Popen([str(path("stockfish"))], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1)

    def ask(commands, stop):
        p.stdin.write(commands)
        p.stdin.flush()
        keep = []
        while not keep or not keep[-1].startswith(stop):
            keep.append(p.stdout.readline())
        return keep
    out = []
    for r in rows:
        b, got = chess.Board(r["fen"]), []
        for m, _ in r["top"]:
            c = b.copy(stack=False)
            c.push_uci(m)
            if c.is_checkmate() or c.is_stalemate():
                got.append(1e5 * c.is_checkmate())
            elif c.is_check():
                s = [x for x in (re.search(r"score (cp|mate) (-?\d+)", x) for x in ask(f"position fen {c.fen()}\ngo depth 1\n", "bestmove")) if x][-1]
                got.append(-(int(s[2]) if s[1] == "cp" else 3000 if int(s[2]) > 0 else -3000))
            else:
                x = [x for x in ask(f"position fen {c.fen()}\neval\nisready\n", "readyok") if x.startswith("NNUE evaluation") and "white side" in x][-1]
                got.append(100 * float(re.search(r"([+-]?\d+\.\d+)", x)[1]) * (1 if b.turn else -1))
        out.append(got)
    p.stdin.write("quit\n")
    p.stdin.flush()
    return out


def from_own_move(loss, p, v, margin):
    """Expected loss when each candidate is the starting move as often as `p` says."""
    n, out = np.arange(len(loss)), np.zeros(len(loss))
    for j in range(3):
        w = v - margin
        w[:, j] = v[:, j]
        pick = w.argmax(1)
        pick = np.where(w[n, pick] <= v[:, j], j, pick)
        out += p[:, j] * loss[n, pick]
    return out


def report(name, base, v):
    rows = [(*b, list(x)) for b, x in zip(base, v)]
    s, (loss, p, _) = summary(rows, 3), lost(rows)
    own, half = (loss * p).sum(1), np.arange(len(v)) % 2 == 0
    fit = {m: from_own_move(loss, p, v, m) for m in MARGINS}
    a, b = (min(MARGINS, key=lambda m: fit[m][h].mean()) for h in (~half, half))
    gain = own - np.where(half, fit[a], fit[b])
    n = np.arange(len(v))
    rule = min(float(loss[n, np.where((v >= t).any(1), (v >= t).argmax(1), v.argmax(1))].mean()) for t in range(-400, 401, 25))
    print(f"  {name:22} crowd {s['with order']:.3f}, gain {s['gain over first']} ({s['order']}) | own {own.mean() - gain.mean():.3f}, "
          f"gain {gain.mean():.3f} ± {1.96 * gain.std() / len(gain) ** 0.5:.3f} (margins {a}, {b}) | rule {rule:.3f}", flush=True)


def main() -> None:
    dev = device()
    for elo in (1500, 2200, 2600):
        parts = [positions(10 ** 6, elo)[i::24] for i in range(24)]
        rows = [r for p in parts for r in p]
        base = [(r["scores"], [p for _, p in r["top"]]) for r in rows]
        with ProcessPoolExecutor(6) as ex:
            e = [x for p in ex.map(ends, parts) for x in p]
            after, end = torch.from_numpy(np.array([x[0] for x in e])).to(dev), np.array([x[1] for x in e])
            loss, p, _ = lost([(*b, [0, 0, 0]) for b in base])
            print(f"{elo}: {len(rows)} positions; favourite loses {loss[:, 0].mean():.3f}, own move {(loss * p).sum(1).mean():.3f}")
            for f in sys.argv[1:] or NETS:
                m = from_evaluator(make_evaluator(f)).to(dev)
                with torch.no_grad():
                    v = torch.cat([candidate_values(m, after[i:i + 4000]) for i in range(0, len(after), 4000)]).cpu().numpy() * 250.0
                report(f.split("/")[-1][:-5], base, np.where(end == 1, 1e5, np.where(end == 2, 0, v)))
            got = ex.map(judge, [("material", p, (3,), {"captures": "settle"}) for p in parts])
            report("material, one move", base, np.array([r[2] for g in got for r in g], float))
            if elo == 1500:
                v = np.array([x for g in ex.map(stockfish_net, parts) for x in g], float)
                quiet = ~np.array([x[2] for x in e])
                report("Stockfish's network", base, v)
                report("  same, no checks", [b for b, k in zip(base, quiet) if k], v[quiet])


if __name__ == "__main__":
    main()
