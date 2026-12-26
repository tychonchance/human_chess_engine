"""How accurate is a check for critical positions, and how long does it take a person?

    python -I -m hce.accuracy read 7  # what a person could read off each of the 655,000 boards, kept; minutes
    python -I -m hce.accuracy         # the tables; needs `extract`, `label` and `odds` from hce.habits too

Tycho's measures of 26 December 2026, next to Elo at equal time (ADR 0007). Positions come
from published classical games, so the moves, the clock times and the ratings are real.

    critical   Stockfish's best move leads its second best by LEAD in expected score
    hidden     it leads by HIDDEN, and Maia-3 at the player's rating plays it less than half the time
    mistake    the move really played lost COSTLY or more, by Lichess's evaluations

Accuracy is the chance that a check ranks a critical position above an ordinary one (50% is
a coin toss), with the share of critical positions it flags and the share of its flags that are
right. Time comes from config/costs.toml, over the real positions of games of each length.
"""

from __future__ import annotations

import json
from collections import Counter
from multiprocessing import Pool

import chess
import numpy as np

from .config import costs_cfg
from .cost import price
from .critical import win
from .data import _save
from .habits import BANDS, COSTLY, DIR, FINE, LABELS, ODDS, load, lost, pace, sample
from .triggers import VALUE, _under_threat

LEAD, HIDDEN, FLAGS, MOVES = 0.20, 0.10, 10, 40
LENGTHS, NEAR, READ = (20, 30, 40, 60), 2, DIR / "parts.npz"
PARTS = ("in check", "just captured", "threatened", "wins", "king", "captures", "checks", "men")


def parts(row: tuple[str, bool]) -> list[int]:
    """What a person can read off the board: PARTS, then how many of their own men are
    attacked and how many enemy men they attack, which set how long the reading takes."""
    fen, took = row
    b = chess.Board(fen)
    us, legal = b.turn, list(b.legal_moves)
    mine = [s for s in chess.SquareSet(b.occupied_co[us]) if b.piece_type_at(s) != chess.KING]
    theirs = [s for s in chess.SquareSet(b.occupied_co[not us]) if b.piece_type_at(s) != chess.KING]
    good = {m.to_square for m in legal if b.is_capture(m) and not b.is_en_passant(m) and (
        VALUE[b.piece_type_at(m.to_square)] >= VALUE[b.piece_type_at(m.from_square)] or not b.attackers(not us, m.to_square))}
    king = b.king(us)
    zone = chess.SquareSet(chess.BB_KING_ATTACKS[king]) | chess.SquareSet.from_square(king)
    near = set().union(*(b.attackers(not us, s) for s in zone))
    return [b.is_check(), took, sum(_under_threat(b, s) for s in mine), len(good), len(near), sum(b.is_capture(m) for m in legal),
            sum(b.gives_check(m) for m in legal), chess.popcount(b.occupied),
            sum(bool(b.attackers(not us, s)) for s in mine), sum(bool(b.attackers(us, s)) for s in theirs)]


def read(d: dict, workers: int) -> None:
    rows = [(f.decode(), bool(t)) for f, t in zip(d["fen"], d["took"])]
    with Pool(workers) as pool:
        _save(READ, parts=np.array(pool.map(parts, rows, 2000), np.int8))


def rule(x: np.ndarray) -> np.ndarray:
    """The manual's rule (hce.triggers.rule_trigger), from the parts."""
    return x[:, 0].astype(bool) | x[:, 1].astype(bool) | (x[:, 2] > 0) | (x[:, 3] > 0) | (x[:, 4] >= 3)


def seconds(x: np.ndarray) -> dict[str, np.ndarray]:
    """How long each check takes in each position. The steps are a guess, the prices are the config's."""
    def cost(**ops):
        return price(Counter(ops))

    look, test, compare, add = cost(scan_board=1), cost(test_pattern=1), cost(compare_branch=1), cost(add_subtract=1)
    steps = [(np.full(len(x), compare), x[:, 0] + x[:, 1] > 0),       # in check, or a man was just captured
             (look + test * x[:, 9], x[:, 3] > 0),                    # each enemy man I attack: is it worth taking?
             (look + test * x[:, 8], x[:, 2] > 0),                    # each of my men attacked: is it in danger?
             (np.full(len(x), look), x[:, 4] >= 3)]                   # my king's surroundings
    total, going = np.zeros(len(x)), np.ones(len(x), bool)
    for spent, found in steps:                                        # the rule stops at the first yes
        total += np.where(going, spent, 0)
        going &= ~found
    every = sum(s for s, _ in steps) + look                           # points need every step, and the checks I can give
    adds = add * np.maximum((x[:, :7] > 0).sum(1), 0)
    return {"12 or more men": np.full(len(x), compare), "a capture is legal": np.full(len(x), look),
            "the manual's rule": np.minimum(total, costs_cfg()["seconds"]["rule_trigger_cap"]),
            "points, short": np.full(len(x), 2 * look + compare + 2 * add), "points, long": every + adds}


def design(x: np.ndarray, short: bool = False) -> np.ndarray:
    """What the points are given for. The short version uses only how many captures I have, how many men bear on
    my king's surroundings, and how many men are left."""
    caps = np.array([1, 1, 3, 3, 4, 6, 4, 32])
    use = [PARTS.index(p) for p in (("captures", "king", "men") if short else PARTS)]
    return np.column_stack([np.minimum(x[:, use], caps[use]) / caps[use], x[:, 7] >= 12, np.ones(len(x))])


def fit(x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """Logistic regression by Newton's method, lightly shrunk."""
    w = np.zeros(x.shape[1])
    for _ in range(30):
        p = 1 / (1 + np.exp(-x @ w))
        w -= np.linalg.solve((x * (p * (1 - p))[:, None]).T @ x + np.eye(len(w)), x.T @ (p - y) + w)
    return w


def crossed(x: np.ndarray, y: np.ndarray, game: np.ndarray) -> np.ndarray:
    """Each position's score from weights fitted on the other half of the games."""
    out, half = np.zeros(len(y)), game % 2
    for h in (0, 1):
        out[half == h] = x[half == h] @ fit(x[half != h], y[half != h])
    return out


def ranks(signal: np.ndarray) -> np.ndarray:
    _, i, n = np.unique(signal, return_inverse=True, return_counts=True)
    return (np.cumsum(n) - (n - 1) / 2)[i]


def accuracy(signal: np.ndarray, y: np.ndarray) -> tuple[float, float]:
    """The chance that a critical position ranks above an ordinary one, ties half, and its 95% margin."""
    a, b = int(y.sum()), int((~y).sum())
    p = (ranks(signal)[y].sum() - a * (a + 1) / 2) / (a * b)
    q, r = p / (2 - p), 2 * p * p / (1 + p)
    return p, 1.96 * ((p * (1 - p) + (a - 1) * (q - p * p) + (b - 1) * (r - p * p)) / (a * b)) ** 0.5


def flagged(signal: np.ndarray, share: float) -> np.ndarray:
    """A yes/no check as it is; otherwise the `share` of positions where the signal is strongest."""
    if len(np.unique(signal)) == 2:
        return signal == signal.max()
    pick = np.zeros(len(signal), bool)
    pick[np.argsort(-signal, kind="stable")[:round(share * len(signal))]] = True
    return pick


def labelled(d: dict) -> tuple[np.ndarray, np.ndarray]:
    """Rows with a Stockfish label, and the best move's lead in each."""
    rows = [json.loads(line) for line in open(LABELS)]
    sf = np.array([r["sf"][:2] for r in rows])
    return np.array([r["row"] for r in rows]), win(sf[:, 0]) - win(sf[:, 1])


def line(name: str, s: np.ndarray, y: np.ndarray) -> str:
    f = flagged(s.astype(float), FLAGS / MOVES)
    p, err = accuracy(s.astype(float), y)
    return f"{name} | {p:.1%} ± {err:.1%} | {f.mean() * MOVES:.1f} | {f[y].mean():.0%} | {y[f].mean():.1%}"


def by_sense(d: dict, at: np.ndarray, speed: np.ndarray, loss: np.ndarray, checks: dict) -> None:
    """What a check could add for players with a poor, middling or good danger sense. A player's sense comes
    from half of their games (how much slower they are on costly mistakes than on moves that lose nothing),
    and everything else from the other half, so chance doesn't decide the groups."""
    size, bad, fine = d["player"].max() + 1, loss >= COSTLY, loss < FINE
    group = np.full(len(d["player"]), -1)
    for h in (0, 1):
        k = at[d["game"][at] % 2 != h]
        n, m = ([np.bincount(d["player"][k[c[k]]], w[k[c[k]]] if w is not None else None, size) for w in (None, speed)] for c in (bad, fine))
        ok = (n[0] >= 3) & (m[0] >= 20)
        sense = np.where(ok, n[1] / np.maximum(n[0], 1) - m[1] / np.maximum(m[0], 1), np.nan)
        cuts = np.nanquantile(sense, (1 / 3, 2 / 3))
        t = at[(d["game"][at] % 2 == h) & ok[d["player"][at]]]
        group[t] = np.digitize(sense[d["player"][t]], cuts)
    print("\nBy danger sense | moves | rating | danger sense in the other games | costly mistakes in 40 moves | of them played fast | "
          "fast ones flagged, in 40 moves: " + ", ".join(checks))
    for g, name in enumerate(("poor", "middling", "good")):
        k = np.flatnonzero(group == g)
        b, quick = bad[k], bad[k] & (speed[k] < 0.5)
        print(f"{name} | {len(k)} | {d['elo'][k].mean():.0f} | {speed[k][b].mean() - speed[k][fine[k]].mean():.3f} ± "
              f"{1.96 * speed[k][b].std() / b.sum() ** 0.5:.3f} | {40 * b.mean():.2f} | {quick.sum() / b.sum():.0%} | "
              + ", ".join(f"{40 * (quick & c[k]).mean():.2f}" for c in checks.values()))


def main() -> None:
    d, x = load(), np.load(READ)["parts"].astype(float)
    loss, speed = lost(d), pace(d)
    known = np.flatnonzero(~np.isnan(speed) & ~np.isnan(loss))
    wrong, own = (loss[known] >= COSTLY).astype(float), speed[known, None] ** [1, 2, 3]
    fitted = {"points, short": design(x[known], True), "points, long": design(x[known]),
              "own time and short points": np.hstack([own, design(x[known], True)]), "own time and long points": np.hstack([own, design(x[known])])}
    for name, seen in fitted.items():
        fitted[name] = np.zeros(len(x))
        fitted[name][known] = crossed(seen, wrong, d["game"][known])
    signals = {"12 or more men": x[:, 7] >= 12, "a capture is legal": x[:, 5] > 0, "the manual's rule": rule(x),
               "the player's own time": speed, **fitted}
    i, lead = labelled(d)
    maia = {int(j): dict(json.loads(line)["top"]) for j, line in zip(sample(d), open(ODDS))}
    best = {r["row"]: r["sf"][4] for r in map(json.loads, open(LABELS))}
    finds = np.array([maia[j].get(best[j], 0.0) for j in i])
    targets = {f"critical (lead {LEAD})": (i, lead >= LEAD), f"hidden (lead {HIDDEN}, a human finds it under half the time)": (i, (lead >= HIDDEN) & (finds < 0.5)),
               "real costly mistake": (known, loss[known] >= COSTLY)}
    for what, (at, y) in targets.items():
        print(f"\n{what}: {len(at)} positions, {y.mean() * MOVES:.1f} in {MOVES} moves\n"
              f"check | accuracy | flags in {MOVES} moves | share of them flagged | flags that are right")
        for name, s in signals.items():
            print(line(name, s[at], y))
    print("\nWhat the players really did | positions | median seconds | played the best move | costly mistakes | share of all costly mistakes")
    played, all_ = np.array([d["move"][j].decode() == best[j] for j in i]), np.nansum(loss[i] >= COSTLY)
    for (what, (_, y)), c in zip([*list(targets.items())[:2], ("a lead under 0.1", (i, None))], (lead >= LEAD, (lead >= HIDDEN) & (finds < 0.5), (lead < HIDDEN))):
        print(f"{what} | {c.sum()} | {np.median(d['spent'][i][c]):.0f} | {played[c].mean():.0%} | {(loss[i][c] >= COSTLY).mean():.1%} | "
              f"{(loss[i][c] >= COSTLY).sum() / all_:.0%} of {all_}")
    at, y = targets["real costly mistake"]
    print("\nReal costly mistakes, accuracy by rating: " + " | ".join(signals))
    for lo, hi in BANDS:
        k = (d["elo"][at] >= lo) & (d["elo"][at] < hi)
        print(f"{lo}-{hi} | " + " | ".join("{:.0%} ± {:.0%}".format(*accuracy(s[at][k].astype(float), y[k])) for s in signals.values()))
    picked = np.zeros(len(x), bool)
    picked[at] = flagged(fitted["points, short"][at], FLAGS / MOVES)
    by_sense(d, at, speed, loss, {"a capture is legal": x[:, 5] > 0, "the manual's rule": rule(x), "points, short": picked, "every mistake": loss >= COSTLY})
    print("\nTime to calculate, over every move of real games of about that length (cost constants at -50% and +50%)")
    last = np.zeros(d["game"].max() + 1, int)
    np.maximum.at(last, d["game"], d["ply"])
    cost = seconds(x)
    for n in LENGTHS:
        k = np.abs((last[d["game"]] + 2) // 2 - n) <= NEAR
        used = d["spent"][k & (d["spent"] >= 0)].mean() * n / 60
        print(f"{n} moves ({len(set(d['game'][k]))} games, players used {used:.0f} minutes): " + "; ".join(
            f"{name} {c[k].mean():.0f} s a move, {c[k].mean() * n / 60:.0f} min ({c[k].mean() * n / 120:.0f} to {c[k].mean() * n / 40:.0f})" for name, c in cost.items()))


if __name__ == "__main__":
    import sys
    if sys.argv[1:2] == ["read"]:
        read(load(), int(sys.argv[2]))
    else:
        main()
