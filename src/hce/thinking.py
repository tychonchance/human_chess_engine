"""Why does a warning help a strong player so little? What longer thinking saves, by kind of warning.

    python -m hce.thinking        # needs the move logs of the "longer" matches; about 5 minutes, kept

Positions come from the games of the Stockfish limited to 929 nodes a move (about 2500).
In each, that player and the 1,791-node one (about 2700) choose as usual and after 8
times as many nodes. The loss of each choice is judged by a longer search of the same
moves. Three kinds of perfect warning are compared at the same number of warnings:

    critical   the best move leads the second best by a lot
    hidden     the same, but only where the player's first thought (a search an eighth as
               long as usual) is not the best move
    random     any move
"""

from __future__ import annotations

import glob
import json
from multiprocessing import Pool

import chess
import chess.engine
import numpy as np

from .config import ROOT, path
from .critical import FILE, MOVES, win
from .hybrid import WARNING_NODES

LOGS, OUT = ROOT / "results/raw/longer", FILE.parent / "thinking.jsonl"
PLAYERS, LONGER, ANYWHERE, WARNED, JUDGE = (929, 1791), 8, 4000, 600, 100_000


def logged(trigger: str) -> list[dict]:
    files = sorted(glob.glob(f"{LOGS}/hyb-sfn929-{trigger}-*/chunk_*.moves/*.jsonl"))
    return [json.loads(line) for f in files for line in open(f)]


def study(fens: list[str]) -> list[dict]:
    """The warning's lead, and what each amount of thinking chooses and loses."""
    out = []
    with chess.engine.SimpleEngine.popen_uci(str(path("stockfish")), timeout=120) as e:
        e.configure({"Threads": 1, "Hash": 16})

        def look(b, nodes, **kw):
            return e.analyse(b, chess.engine.Limit(nodes=nodes), game=object(), **kw)

        def score(info, b):
            return float(win(max(-3000, min(3000, info["score"].pov(b.turn).score(mate_score=100_000)))))

        for fen in fens:
            b = chess.Board(fen)
            two = look(b, WARNING_NODES, multipv=2)
            chosen = {str(n): look(b, n)["pv"][0] for p in PLAYERS for n in (p // LONGER, p, p * LONGER)}
            moves = list(dict.fromkeys([two[0]["pv"][0], *chosen.values()]))
            worth = {i["pv"][0]: score(i, b) for i in look(b, JUDGE, multipv=len(moves), root_moves=moves)}
            top = max(worth.values())
            out.append({"fen": fen, "lead": score(two[0], b) - score(two[1], b), "best": two[0]["pv"][0].uci(),
                        "chosen": {n: m.uci() for n, m in chosen.items()}, "loss": {n: top - worth[m] for n, m in chosen.items()}})
    return out


def main() -> None:
    if not OUT.exists():
        rng = np.random.default_rng(0)
        pools = {"anywhere": (logged("random"), ANYWHERE), "warned": ([m for m in logged("critical") if m["critical"]], WARNED)}
        rows = []
        with Pool(3) as pool:
            for name, (moves, n) in pools.items():
                fens = [f for f in dict.fromkeys(m["fen"] for m in moves) if chess.Board(f).legal_moves.count() > 1]
                fens = [fens[i] for i in rng.choice(len(fens), min(n, len(fens)), replace=False)]
                for part in pool.imap(study, [fens[i:i + 50] for i in range(0, len(fens), 50)]):
                    rows += [r | {"from": name} for r in part]
        OUT.write_text("".join(json.dumps(r) + "\n" for r in rows))
    rows = [json.loads(line) for line in OUT.read_text().splitlines()]
    anywhere = [r for r in rows if r["from"] == "anywhere"]
    warned = [r for r in rows if r["from"] == "warned"]
    lead = np.array([r["lead"] for r in anywhere])
    print(f"{len(anywhere)} positions anywhere, {len(warned)} where the critical warning fired in a match")
    for p in PLAYERS:
        usual, longer, first = str(p), str(p * LONGER), str(p // LONGER)

        def line(name, group):
            lost, save = (np.array(x) for x in zip(*((r["loss"][usual], r["loss"][usual] - r["loss"][longer]) for r in group)))
            print(f"  {name:34s} {len(group):5d} | {np.mean([r['chosen'][usual] == r['best'] for r in group]):.0%} | {lost.mean():.4f} | "
                  f"{save.mean():.4f} ± {1.96 * save.std() / len(save) ** 0.5:.4f} | {np.mean([r['chosen'][usual] != r['chosen'][longer] for r in group]):.0%}")

        print(f"\n{p} nodes: kind | positions | already plays the best move | loses | longer thinking saves | changes the move")
        line("anywhere", anywhere)
        line("critical, from the matches", warned)
        hidden = lead * np.array([r["chosen"][first] != r["best"] for r in anywhere])
        for per_game in (1.3, 2.5, 5):
            n = round(per_game * len(anywhere) / MOVES)
            for name, signal in (("critical", lead), ("hidden", hidden)):
                pick = np.argsort(-signal, kind="stable")[:n]
                line(f"{name}, {per_game} in 40 (from {signal[pick[-1]]:.3f})", [anywhere[i] for i in pick])


if __name__ == "__main__":
    main()
