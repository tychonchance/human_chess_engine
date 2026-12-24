"""How should a player spend a fixed amount of thinking time?

    python -m hce.spending        # needs data/critical/thinking.jsonl; 10 to 20 minutes the first time, kept

A Stockfish limited by nodes stands in for the player, and nodes stand in for time. In
4,000 positions from its games it chooses a move after 9 different amounts of thinking,
and a much longer search says what each choice loses. A split is then: think `longer`
times as long on the moves a signal picks, and less on all the others, so that the
average move costs the same as before. The saving is over the same player spending the
same time evenly. Signals, picked at the same number of moves in 40:

    hidden      perfect: the best move leads by a lot, and the first thought isn't it
    critical    perfect: the best move leads by a lot
    unsettled   the player's own: how lately its choice changed as it thought; no engine needed
    random      any move
"""

from __future__ import annotations

import json
from multiprocessing import Pool

import chess
import chess.engine
import numpy as np

from .config import path
from .critical import FILE, MOVES, win
from .thinking import OUT as POSITIONS

GRID, JUDGE, OUT = [116 * 2 ** k for k in range(9)], 200_000, FILE.parent / "spending.jsonl"
PLAYERS = {929: "2500", 1347: "2600", 1791: "2700"}


def study(rows: list[dict]) -> list[dict]:
    """The move chosen after each amount of thinking, and what it loses."""
    out = []
    with chess.engine.SimpleEngine.popen_uci(str(path("stockfish")), timeout=120) as e:
        e.configure({"Threads": 1, "Hash": 16})
        for r in rows:
            b = chess.Board(r["fen"])
            chosen = [e.play(b, chess.engine.Limit(nodes=n), game=object()).move for n in GRID]
            moves = list(dict.fromkeys([chess.Move.from_uci(r["best"]), *chosen]))
            infos = e.analyse(b, chess.engine.Limit(nodes=JUDGE), game=object(), multipv=len(moves), root_moves=moves)
            worth = {i["pv"][0]: float(win(max(-3000, min(3000, i["score"].pov(b.turn).score(mate_score=100_000))))) for i in infos}
            top = max(worth.values())
            out.append({"fen": r["fen"], "lead": r["lead"], "best": r["best"], "chosen": [m.uci() for m in chosen],
                        "loss": [top - worth[m] for m in chosen]})
    return out


def loss_after(loss: np.ndarray, nodes: float) -> np.ndarray:
    """Each position's loss after `nodes`, between the measured amounts on a log scale."""
    x = np.clip(np.log2(nodes / GRID[0]), 0, len(GRID) - 1)
    k = min(int(x), len(GRID) - 2)
    return loss[:, k] * (k + 1 - x) + loss[:, k + 1] * (x - k)


def split(nodes: float, share: float, longer: float) -> float:
    """Nodes for an ordinary move, when a `share` of moves gets `longer` times as many."""
    return nodes / (1 + share * (longer - 1))


def main() -> None:
    if not OUT.exists():
        rows = [r for r in map(json.loads, POSITIONS.read_text().splitlines()) if r["from"] == "anywhere"]
        with Pool(4) as pool:
            done = [r for part in pool.imap(study, [rows[i:i + 50] for i in range(0, len(rows), 50)]) for r in part]
        OUT.write_text("".join(json.dumps(r) + "\n" for r in done))
    rows = [json.loads(line) for line in OUT.read_text().splitlines()]
    loss, lead = np.array([r["loss"] for r in rows]), np.array([r["lead"] for r in rows])
    print(f"{len(rows)} positions. Loss a move by nodes: " + ", ".join(f"{n}: {m:.4f}" for n, m in zip(GRID, loss.mean(0))))
    elo = 228 / MOVES / (loss_after(loss, 929).mean() - loss_after(loss, 1791).mean())  # 929 and 1,791 nodes are 228 Elo apart in matches
    print(f"a point saved in 40 moves is worth about {elo:.0f} Elo")
    for n, label in PLAYERS.items():
        even = loss_after(loss, n)
        seen = max(k for k, g in enumerate(GRID) if g <= n)  # what the player has thought by its usual time
        late = np.array([max([k for k in range(1, seen + 1) if r["chosen"][k] != r["chosen"][k - 1]], default=0) for r in rows])
        jitter = np.random.default_rng(0).random(len(rows))
        signals = {"hidden": lead * [r["chosen"][0] != r["best"] for r in rows], "critical": lead, "unsettled": late + jitter, "random": jitter}
        print(f"\n{label} ({n} nodes): signal | moves in 40 | times as long | ordinary moves get | saved in 40 moves | about Elo")
        for name, signal in signals.items():
            order = np.argsort(-signal, kind="stable")
            for per_game in (2.5, 5, 10, 15):
                picked = np.zeros(len(rows), bool)
                picked[order[:round(per_game / MOVES * len(rows))]] = True
                best = None
                for longer in (2, 4, 8, 16):
                    b = split(n, picked.mean(), longer)
                    save = (even - np.where(picked, loss_after(loss, b * longer), loss_after(loss, b))) * MOVES
                    if best is None or save.mean() > best[1].mean():
                        best = longer, save, b / n
                longer, save, b = best
                m, err = save.mean(), 1.96 * save.std() / len(save) ** 0.5
                print(f"  {name:9s} | {per_game:4} | {longer:2d} | {b:.0%} | {m:+.3f} ± {err:.3f} | {m * elo:+.0f} ± {err * elo:.0f}")


if __name__ == "__main__":
    main()
