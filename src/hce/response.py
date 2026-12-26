"""What a warning is worth when the warned player chooses like a stronger human, not perfectly.

    python -m hce.response       # asks Maia-3 once (about 7 minutes on the Mac), then prints the table

On 3,000 held-out positions per rating, the player's own odds over the three
candidates give the expected loss. At warned positions the odds are replaced by
those of a higher Maia-3 setting. "Anywhere" is the same change at random positions,
so the difference is what knowing where to think adds. Points per game of 40 moves.
"""

from __future__ import annotations

import json
import subprocess
import sys

import numpy as np

from . import players
from .critical import FILE, MOVES, TAKE, board_of, win
from .config import ROOT
from .data import SPLITS, pack
from .train import MISSING

SETTINGS = {1500: (1500, 1900, 2300, 2600, 3000, 4000), 2200: (2200, 2600, 3000, 4000), 2600: (2600, 3000, 3500, 4500)}
EACH, ASK, ODDS = 3000, FILE.with_name("odds.in"), FILE.with_name("odds.jsonl")


def ask(boards, ratings) -> None:
    ask_maia([(b.fen(), s) for b, e in zip(boards, ratings) for s in SETTINGS[e]], ASK, ODDS)


def ask_maia(positions, asked, odds) -> None:
    """Maia-3's likeliest moves for each (position, rating), one line each in the file `odds`."""
    asked.write_text("".join(json.dumps({"fen": fen, "moves": [], "elo": s}) + "\n" for fen, s in positions))
    subprocess.run([sys.executable, str(ROOT / "agpl/maia_policy/maia_policy_batch.py"), str(asked), str(odds), "--",
                    *players.maia_command(players.maia(1500) | {"device": "mps"}, 1)[1:]], check=True)


def candidates_after() -> np.ndarray:
    """Packed positions after the candidates of every position in FILE, in its order."""
    parts = []
    for f in sorted((ROOT / "data/phase1").glob("lichess_*.npz")):
        z = np.load(f)
        k = (z["split"] == SPLITS.index("val")) & (z["score"] != MISSING).all(1)
        parts.append((z["after"][k], z["rating"][k]))
    after, rating = (np.concatenate(x) for x in zip(*parts))
    return after[np.concatenate([np.flatnonzero(rating == e)[:n] for e, n in TAKE])]


def main() -> None:
    z, after = np.load(FILE), candidates_after()
    sf, score, rating = z["sf"], win(z["score"]), z["rating"]
    gap = np.where(sf[:, 2] > 1, win(sf[:, 0]) - win(sf[:, 1]), 0)
    loss = np.maximum(win(sf[:, 0]), score.max(1))[:, None] - score
    pick = np.concatenate([np.flatnonzero(rating == e)[:EACH] for e in SETTINGS])
    boards = [board_of(z["root"][i]) for i in pick]
    if not ODDS.exists():
        ask(boards, [int(rating[i]) for i in pick])
    lines, odds = iter(ODDS.read_text().splitlines()), {}
    for i, b in zip(pick, boards):
        where, names = {bytes(after[i, j]): j for j in range(3)}, {}
        for m in list(b.legal_moves):
            b.push(m)
            j = where.get(bytes(pack(b)))
            b.pop()
            if j is not None:
                names[m.uci()] = j
        for s in SETTINGS[int(rating[i])]:
            q = np.full(3, 1e-9)
            for m, p in json.loads(next(lines))["top"]:
                if m in names:
                    q[names[m]] = p
            odds[i, s] = q / q.sum()
    rng = np.random.default_rng(0)
    for e, settings in SETTINGS.items():
        k = np.array([i for i in pick if rating[i] == e])
        n, lose, boot = len(k) / MOVES, loss[k], rng.integers(0, len(k), (300, len(k)))
        q = {s: np.array([odds[i, s] for i in k]) for s in settings}
        own = (q[e] * lose).sum(1)
        print(f"\n{e}: every move at a higher setting saves " + ", ".join(f"{s}: {(own - (q[s] * lose).sum(1)).sum() / n:.2f}" for s in settings[1:]))
        for name, signal in (("critical", gap[k]), ("critical, not obvious", gap[k] * (1 - q[e].max(1)))):
            for each in (2.5, 5, 10):
                t = np.zeros(len(k), bool)
                t[np.argsort(-signal, kind="stable")[:round(each * n)]] = True
                out = []
                for s in settings[1:]:
                    g = own - (q[s] * lose).sum(1)
                    out.append(f"{s}: {(g * t).sum() / n:.2f} ± {1.96 * np.std((g * t)[boot].sum(1) / n):.2f} (anywhere {g.mean() * each:.2f})")
                print(f"  {each} warnings, {name}: " + ", ".join(out) + f", perfect: {((own - lose.min(1)) * t).sum() / n:.2f}")


if __name__ == "__main__":
    main()
