"""Critical positions where the moves are not forced, and where a player is likely to go wrong.

    python -I -m hce.forcing read 7   # attacks between men and material on all 655,000 boards, kept; a minute
    python -I -m hce.forcing          # forced and free critical positions; needs the labels of hce.habits
    python -I -m hce.forcing check    # the attack count: a check for where players go wrong
    python -I -m hce.forcing stronger # what extra time puts right for the 2500 and the 2700 player

Tycho, 28 December 2026. In the usual sense of the words, a forcing move is a check, a capture or
a threat, which leaves the opponent few sensible replies, and a forced move is the reply to one.
So a position can be free in two ways:

    not forced on me   the opponent's last move was no check, capture or new threat
    quiet answer       the best move is itself no check, capture, promotion or new threat

The attack count, for a person: if material is within 2 points, count every attack of a man on an
enemy man, both sides. MANY or more is a warning, or FEW less when under 2 minutes a move are left.
"""

from __future__ import annotations

import json
import sys
from multiprocessing import Pool

import chess
import numpy as np

from .accuracy import LEAD, LENGTHS, MOVES, NEAR, accuracy, crossed, labelled, line
from .config import costs_cfg
from .data import _save
from .habits import BANDS, COSTLY, DIR, LABELS, ODDS, load, lost, pace, sample
from .triggers import VALUE, _under_threat

WIDE, READ = 0.10, DIR / "attacks.npz"
LEVEL, MANY, FEW, SHORT = 2, 6, 3, 120  # points, attacks, attacks, seconds a move


def threats(b: chess.Board, by: bool) -> set[int]:
    """Enemy men that `by` threatens to win: attacked by a cheaper man, or attacked and undefended."""
    return {s for s in chess.SquareSet(b.occupied_co[not by]) if b.piece_type_at(s) != chess.KING and _under_threat(b, s)}


def mates(b: chess.Board, by: bool) -> bool:
    """Whether `by` could give mate at once, if it were their move."""
    b = b.copy(stack=False)
    if b.turn != by:
        if b.is_check():
            return False
        b.push(chess.Move.null())
    for m in b.legal_moves:
        if b.gives_check(m):
            b.push(m)
            if b.is_checkmate():
                return True
            b.pop()
    return False


def is_forcing(b: chess.Board, m: chess.Move) -> bool:
    """A check, a capture, a promotion, or a move that makes a new threat: to win a man, or to mate."""
    if b.is_capture(m) or m.promotion or b.gives_check(m):
        return True
    us, old = b.turn, threats(b, b.turn)
    after = b.copy(stack=False)
    after.push(m)
    return bool(threats(after, us) - old) or (mates(after, us) and not mates(b, us))


def flags(row: tuple[str, str, str, str]) -> tuple[bool, bool]:
    """Was the opponent's last move forcing? Is the best move?"""
    before, last, now, best = row
    return is_forcing(chess.Board(before), chess.Move.from_uci(last)), is_forcing(chess.Board(now), chess.Move.from_uci(best))


def attacks(fen: bytes) -> tuple[int, int]:
    """Attacks of a man on an enemy man, both sides, and how far apart the sides are in points."""
    b, worth = chess.Board(fen.decode()), dict(zip(chess.PIECE_TYPES, (1, 3, 3, 5, 9, 0)))
    points = sum(worth[p.piece_type] * (1 if p.color else -1) for p in b.piece_map().values())
    return sum(len(b.attackers(not c, s)) for c in chess.COLORS for s in chess.SquareSet(b.occupied_co[c])), abs(points)


def read(workers: int) -> None:
    with Pool(workers) as pool:
        count, apart = np.array(pool.map(attacks, load()["fen"].tolist(), 5000), np.int16).T
    _save(READ, count=count, apart=apart)


def check() -> None:
    d, z = load(), np.load(READ)
    loss, speed, count, level = lost(d), pace(d), z["count"].astype(int), z["apart"] <= LEVEL
    short = d["clock"] / np.maximum(41 - (d["ply"] // 2 + 1), 8) < SHORT
    enough = MANY - FEW * short
    warn, points = level & (count >= enough), count + 10 * level + FEW * short
    known = np.flatnonzero(~np.isnan(speed) & ~np.isnan(loss))
    wrong, both = loss[known] >= COSTLY, np.zeros(len(count))
    x = np.column_stack([speed[known], speed[known] ** 2, np.minimum(points[known], 30) / 10, np.ones(len(known))])
    both[known] = crossed(x, wrong.astype(float), d["game"][known])
    signals = {"attack count, yes or no": warn, "attack count, as points": points, "own time": speed, "own time and points": both}
    i, lead, on_me, loud, finds = free(d)
    aims = {"real costly mistake": (known, wrong), "lead 0.1, not forced on me": (i, (lead >= WIDE) & ~on_me),
            "lead 0.1, not forced, quiet answer": (i, (lead >= WIDE) & ~on_me & ~loud), "hidden": (i, (lead >= WIDE) & (finds < 0.5))}
    for what, (at, y) in aims.items():
        print(f"\n{what}: {len(at)} positions, {y.mean() * MOVES:.1f} in {MOVES} moves\n"
              f"check | accuracy | flags in {MOVES} moves | share of them flagged | flags that are right")
        for name, sig in signals.items():
            print(line(name, sig[at], y))
    print("\nReal costly mistakes, accuracy by rating: " + " | ".join(signals))
    for lo, hi in BANDS:
        k = (d["elo"][known] >= lo) & (d["elo"][known] < hi)
        print(f"{lo}-{hi} | " + " | ".join("{:.0%} ± {:.0%}".format(*accuracy(g[known][k].astype(float), wrong[k])) for g in signals.values()))
    c = costs_cfg()["seconds"]
    cost = c["compare_branch"] + level * (2 * c["compare_branch"] + c["scan_board"] + c["test_pattern"] * np.minimum(count, enough))
    last = np.zeros(d["game"].max() + 1, int)
    np.maximum.at(last, d["game"], d["ply"])
    print(f"\nSeconds a move: {cost.mean():.0f}, at most {cost.max():.0f}. Minutes a game: " + ", ".join(
        f"{n} moves {cost[k].mean() * n / 60:.0f} ({cost[k].mean() * n / 120:.0f} to {cost[k].mean() * n / 40:.0f})"
        for n in LENGTHS for k in [np.abs((last[d["game"]] + 2) // 2 - n) <= NEAR]))


def stronger() -> None:
    """Of what each player's own costly choices lose, how much 4 times the thinking wins back."""
    from .spending import OUT, loss_after
    loss = np.array([json.loads(row)["loss"] for row in open(OUT)])
    rng, who = np.random.default_rng(0), {"2500": 929, "2600": 1347, "2700": 1791}

    def figures(k):
        out = []
        for n in who.values():
            now, later = loss_after(loss[k], n), loss_after(loss[k], 4 * n)
            bad = now >= COSTLY / 2
            out.append((MOVES * bad.mean(), 1 - later[bad].sum() / now[bad].sum(), MOVES * np.where(bad, now - later, 0).mean()))
        return np.array(out)

    f, many = figures(np.arange(len(loss))), np.array([figures(rng.integers(0, len(loss), len(loss))) for _ in range(2000)])
    print("player | own choices losing 0.05 or more, in 40 moves | share of the loss won back with 4 times the thinking | points saved in 40 moves")
    for name, row in zip(who, f):
        print(f"{name} | {row[0]:.1f} | {row[1]:.0%} | {row[2]:.2f}")
    lo, hi = np.quantile(many[:, 2] - many[:, 0], (0.025, 0.975), 0)
    print("2700 less 2500, 95%: " + ", ".join(f"{a:+.3f} to {b:+.3f}" for a, b in zip(lo, hi)))


def free(d: dict) -> tuple:
    """For the labelled rows: which, the best move's lead, was the last move forcing, is the best move
    forcing, and how often Maia-3 finds it."""
    i, lead = labelled(d)
    best = [json.loads(row)["sf"][4] for row in open(LABELS)]
    maia = {int(j): dict(json.loads(row)["top"]) for j, row in zip(sample(d), open(ODDS))}
    assert (d["game"][i - 1] == d["game"][i]).all() and (d["ply"][i - 1] == d["ply"][i] - 1).all()
    todo = [(d["fen"][k - 1].decode(), d["move"][k - 1].decode(), d["fen"][k].decode(), m) for k, m in zip(i, best)]
    with Pool(6) as pool:
        on_me, loud = np.array(pool.map(flags, todo, 500)).T
    return i, lead, on_me, loud, np.array([maia[j].get(m, 0.0) for j, m in zip(i, best)])


def main() -> None:
    d = load()
    loss = lost(d)
    i, lead, on_me, loud, finds = free(d)
    best = [json.loads(row)["sf"][4] for row in open(LABELS)]
    played, bad = np.array([d["move"][k].decode() for k in i]) == np.array(best), loss[i] >= COSTLY
    known = ~np.isnan(loss[i])

    def show(name, k):
        k = k & known
        t = d["spent"][i][k]
        print(f"{name} | {k.sum()} | {MOVES * k.sum() / known.sum():.1f} | {np.median(t):.0f} | {played[k].mean():.0%} | {finds[k].mean():.0%} | "
              f"{bad[k].mean():.1%} | {bad[k].sum() / bad[known].sum():.0%}")

    print("position | n | in 40 moves | median s | best move played | Maia finds it | costly mistake | share of all costly mistakes")
    show("any", known)
    show("forced on me", on_me)
    show("not forced on me", ~on_me)
    for cut in (LEAD, WIDE):
        c = lead >= cut
        show(f"lead {cut}", c)
        for a, x in (("forced on me", on_me), ("not forced", ~on_me)):
            for q, y in (("forcing answer", loud), ("quiet answer", ~loud)):
                show(f"  {a}, {q}", c & x & y)
    print("\nLead 0.1, not forced on me: by rating")
    c = (lead >= WIDE) & ~on_me
    for lo, hi in BANDS:
        e = (d["elo"][i] >= lo) & (d["elo"][i] < hi)
        show(f"{lo}-{hi} all", c & e)
        show(f"{lo}-{hi} quiet", c & e & ~loud)


if __name__ == "__main__":
    if sys.argv[1:2] == ["read"]:
        read(int(sys.argv[2]))
    else:
        {"check": check, "stronger": stronger}.get("".join(sys.argv[1:]), main)()
