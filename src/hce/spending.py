"""How should a player spend a fixed amount of thinking time?

    python -m hce.spending            # needs data/critical/thinking.jsonl; 10 to 20 minutes the first time, kept
    python -m hce.spending pilots     # writes config/jobs/spending-pilots.json: the splits worth playing
    python -m hce.spending matches    # after the pilots: config/jobs/spending.json, at equal time
    python -m hce.spending rematches  # config/jobs/spending-rematches.json: matches on top of the plan again, where
                                      # one side turned out to spend over 3% more, with that put right
                                      # (config/jobs/spending-2600.json: the same at 2600, by hand, with
                                      # nodes in between those of the 2500 and 2700 rematches;
                                      # spending-attacks.json: the attack count as the warning, evened by a pilot)
    python -m hce.spending charged-pilots  # then `charged`: checks on top of the plan, each charged its own time
    python -m hce.spending results    # the matches, from the raw logs

A Stockfish limited by nodes stands in for the player, and nodes stand in for time. In
4,000 positions from its games it chooses a move after 9 different amounts of thinking,
and a much longer search says what each choice loses. A split is then: think `longer`
times as long on the moves a signal picks, and less on all the others, so that the
average move costs the same as before. The saving is over the same player spending the
same time evenly. Signals, picked at the same number of moves in 40:

    hidden      perfect: the best move leads by a lot, and the first thought isn't it
    critical    perfect: the best move leads by a lot
    unsettled   the player's own: how lately its choice changed as it thought; no engine needed
    rule        the manual's board rule: a check, a threat or a good capture
    capture     some capture is legal
    men         at least 12 men are on the board: a control, because captures are rarer in endgames
    random      any move

The share of moves a signal picks in games differs from the share offline. So short
pilot matches measure the nodes a split really spends, and its opponent in the main
match is the same player spending that much on every move.
"""

from __future__ import annotations

import glob
import json
import sys
from multiprocessing import Pool

import chess
import chess.engine
import numpy as np

from . import players
from .config import RAW, ROOT, path
from .critical import FILE, MOVES, win
from .thinking import OUT as POSITIONS
from .triggers import rule_trigger

GRID, JUDGE, OUT = [116 * 2 ** k for k in range(9)], 200_000, FILE.parent / "spending.jsonl"
PLAYERS = {929: "2500", 1347: "2600", 1791: "2700"}
LADDER = {100: 2051, 300: 2196, 1000: 2496, 3000: 2881, 10000: 3127}  # nodes: rating in matches (ADR 0003)
JOBS = ROOT / "config/jobs"
DOUBLING = 243  # Elo for twice the nodes, between 1,000 and 3,000 on the ladder
# Splits to play: signal, its threshold, times as long, share of the usual nodes on ordinary moves, pairs of games at 2700 and below
SPLITS = [("hidden", 0.008, 16, 0.21, 396, 300), ("critical", 0.026, 4, 0.57, 996, 504), ("unsettled", None, 2, 0.74, 996, 504),
          ("hidden", 0.04, 16, 0.52, 396, 300), ("rule", None, 4, 0.36, 996, 504), ("capture", None, 4, 0.36, 996, 504),
          ("men", 12, 4, 0.36, 996, 504)]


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


# The same signals on top of a time plan, against the plan alone: 4 times as long while 12 men or more are on the board
PLAN = ("men", 12, 4, 0.36)
ON_TOP = [("hidden", 0.008, 4, 0.206, 504, 504), ("critical", 0.026, 2, 0.288, 996, 504)]


def splitter(nodes: int, signal: str, threshold: float | None, longer: int, ordinary: float, **plan) -> dict:
    own = {"threshold": threshold, "glance": GRID[0]} if signal == "hidden" else {"threshold": threshold} if threshold else {}
    return players.hybrid(nodes=round(nodes * ordinary), trigger=signal, decider="longer", longer=longer, **own, **plan)


def spent(run: str, player: dict, match: str | None = None) -> tuple[float, float]:
    """Nodes a move and longer thinks a game that a split really had, from the move logs of
    the matches it is named first in, or of one `match`."""
    logs = glob.glob(f"{RAW}/{run}/{match or players.name(player) + '__vs__*'}/chunk_*.moves/*.jsonl")
    games = [[json.loads(line) for line in open(f) if line.endswith("}\n")] for f in logs]
    games = [g for g in games if g and g[0]["trigger"] == player["trigger"]]  # when both sides keep a log
    moves = [m for g in games for m in g]
    return sum(m["nodes"] for m in moves) / len(moves), sum(m["critical"] for m in moves) / len(games)


def write_jobs(main_run: bool) -> None:
    jobs = []
    for nodes in (1791, 929, 1347):
        for *split_, top, below in SPLITS:
            a = splitter(nodes, *split_)
            even = round(spent("spending-pilots", a)[0]) if main_run else nodes
            jobs.append({"type": "match", "run": "spending" if main_run else "spending-pilots", "a": a, "b": players.stockfish_nodes(even),
                         "pairs": (top if nodes == 1791 else below) if main_run else 12, "pairs_per_chunk": 12, "chunks": 1})
    for nodes in (1791, 929):
        for *split_, top, below in ON_TOP:
            a = splitter(nodes, *split_, early=4)
            b = splitter(nodes, *PLAN)
            if main_run:  # the plan's ordinary moves, scaled so that both sides spend the same
                b["nodes"] = round(b["nodes"] * spent("spending-pilots", a)[0] / spent("spending", b)[0])
            jobs.append({"type": "match", "run": "spending" if main_run else "spending-pilots", "a": a, "b": b,
                         "pairs": (top if nodes == 1791 else below) if main_run else 24, "pairs_per_chunk": 12, "chunks": 1})
    (JOBS / f"spending{'' if main_run else '-pilots'}.json").write_text(json.dumps(jobs, indent=1) + "\n")


def write_rematches() -> None:
    jobs = []
    for job in json.loads((JOBS / "spending.json").read_text())[-2 * len(ON_TOP):]:
        a, b, match = job["a"], dict(job["b"]), f"{players.name(job['a'])}__vs__{players.name(job['b'])}"
        if len(glob.glob(f"{RAW}/spending/{match}/chunk_*.pgn")) * job["pairs_per_chunk"] < job["pairs"]:
            continue  # not finished
        ratio = spent("spending", a, match)[0] / spent("spending", b, match)[0]
        if abs(ratio - 1) > 0.03:
            b["nodes"] = round(b["nodes"] * ratio)
            jobs.append(job | {"run": "spending-rematches", "b": b, "pairs": 996})
    (JOBS / "spending-rematches.json").write_text(json.dumps(jobs, indent=1) + "\n")


# A check costs its own time too: seconds a move (docs/critical-accuracy.md), out of the 136 that players at
# classical time controls spend on a move. The opponent, the time plan alone, gets that much more thinking.
CHECKS = {"attacks": (6, 13.0), "questions": (3.4, 20.4), "network": (-5500, 47.0)}
A_MOVE = 91 * 60 / MOVES


def write_charged(main_run: bool) -> None:
    jobs = []
    for job in json.loads((JOBS / "spending-attacks.json").read_text()):
        for check, (threshold, seconds) in CHECKS.items():
            a, b, run = job["a"] | {"trigger": check, "threshold": threshold}, dict(job["b"]), "spending-charged"
            if main_run:
                pilot, name = "spending-attacks" if check == "attacks" else f"{run}-pilot", f"{players.name(a)}__vs__{players.name(b)}"
                b["nodes"] = round(b["nodes"] * spent(pilot, a, name)[0] / spent(pilot, b, name)[0] / (1 - seconds / A_MOVE))
            elif check == "attacks":
                continue  # its own matches show what it spends
            jobs.append(job | {"run": run if main_run else f"{run}-pilot", "a": a, "b": b, "pairs": 504 if main_run else 24})
    (JOBS / f"spending-charged{'' if main_run else '-pilot'}.json").write_text(json.dumps(jobs, indent=1) + "\n")


def results() -> None:
    from .matches import MatchSpec
    from .sprt import pair_scores
    print("split | against | score | Elo | at exactly equal time | pairs | nodes a move | longer thinks a game")
    for job in [j for f in ("spending.json", "spending-rematches.json", "spending-2600.json", "spending-attacks.json", "spending-charged.json") if (JOBS / f).exists() for j in json.loads((JOBS / f).read_text())]:
        m = MatchSpec(**{k: v for k, v in job.items() if k not in ("type", "chunks")})
        name = players.name(m.a)
        if not (s := np.array(pair_scores(sorted(m.dir.glob("chunk_*.pgn")), name))).size:
            continue
        mean, err = s.mean(), 1.96 * s.std() / len(s) ** 0.5
        lo, mid, hi = (400 * np.log10(q / (1 - q)) for q in (mean - err, mean, mean + err))
        nodes, longer = spent(m.run, m.a, m.dir.name)
        even = m.b["nodes"] if m.b["kind"] == "sf_nodes" else spent(m.run, m.b, m.dir.name)[0]
        print(f"{name} | {players.name(m.b)} | {mean:.1%} | {mid:+.0f} ({lo:+.0f} to {hi:+.0f}) | {mid - DOUBLING * np.log2(nodes / even):+.0f} | {len(s)} | {nodes:.0f} | {longer:.1f}")


def main() -> None:
    if len(sys.argv) > 1:
        return {"results": results, "rematches": write_rematches, "charged-pilots": lambda: write_charged(False), "charged": lambda: write_charged(True)}.get(sys.argv[1], lambda: write_jobs(sys.argv[1] == "matches"))()
    if not OUT.exists():
        rows = [r for r in map(json.loads, POSITIONS.read_text().splitlines()) if r["from"] == "anywhere"]
        with Pool(4) as pool:
            done = [r for part in pool.imap(study, [rows[i:i + 50] for i in range(0, len(rows), 50)]) for r in part]
        OUT.write_text("".join(json.dumps(r) + "\n" for r in done))
    rows = [json.loads(line) for line in OUT.read_text().splitlines()]
    loss, lead = np.array([r["loss"] for r in rows]), np.array([r["lead"] for r in rows])
    print(f"{len(rows)} positions. Loss a move by nodes: " + ", ".join(f"{n}: {m:.4f}" for n, m in zip(GRID, loss.mean(0))))
    x, y = [loss_after(loss, n).mean() * MOVES for n in LADDER], list(LADDER.values())
    elo = -np.polyfit(x, y, 1)[0]
    print(f"a point saved in 40 moves is worth about {elo:.0f} Elo (ladder of nodes against loss, correlation {np.corrcoef(x, y)[0, 1]:.3f})")
    for n, label in PLAYERS.items():
        even = loss_after(loss, n)
        seen = max(k for k, g in enumerate(GRID) if g <= n)  # what the player has thought by its usual time
        late = np.array([max([k for k in range(1, seen + 1) if r["chosen"][k] != r["chosen"][k - 1]], default=0) for r in rows])
        jitter = np.random.default_rng(0).random(len(rows))
        signals = {"hidden": lead * [r["chosen"][0] != r["best"] for r in rows], "critical": lead, "unsettled": late + jitter, "random": jitter}
        boards = [chess.Board(r["fen"]) for r in rows]
        signs = {"rule": [rule_trigger(b) for b in boards], "capture": [any(map(b.is_capture, b.legal_moves)) for b in boards],
                 "men": [chess.popcount(b.occupied) >= 12 for b in boards]}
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
        for name, sign in signs.items():
            for longer in (2, 4, 8):
                b = split(n, np.mean(sign), longer)
                save = (even - np.where(sign, loss_after(loss, b * longer), loss_after(loss, b))) * MOVES
                m, err = save.mean(), 1.96 * save.std() / len(save) ** 0.5
                print(f"  {name:9s} | {np.mean(sign) * MOVES:4.0f} | {longer:2d} | {b / n:.0%} | {m:+.3f} ± {err:.3f} | {m * elo:+.0f} ± {err * elo:.0f}")


if __name__ == "__main__":
    main()
