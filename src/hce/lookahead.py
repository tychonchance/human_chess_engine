"""Can a Maia player calculate longer, using only what it already knows?

    python -m hce.lookahead       # asks Maia-3 about 60,000 positions (10 to 20 minutes on the Mac), then prints

Maia-3 plays at a glance and takes no thinking time. Here "longer" means looking
ahead with the same player's own knowledge: its three candidates, the three replies it
expects to each, its own three answers to each of those, and its own judgement (the
value head, at the same rating) of where they lead. The new odds of a candidate are the
old odds times exp(V / t): V is what looking ahead says, and t is how far the player
trusts its first instinct over it (0: not at all).

Measured on held-out positions with a perfect warning (critical and not obvious, five
in 40 moves) and at random positions: expected score saved per warned move.
"""

from __future__ import annotations

import json
import subprocess
import sys

import chess
import numpy as np

from . import players
from .config import ROOT
from .critical import FILE, MOVES, board_of, win
from .data import pack
from .response import EACH, SETTINGS, candidates_after

HERE, WIDTH, WARNED, ELSEWHERE = FILE.parent, 3, 5, 200


def ask(rows: list[dict], name: str) -> list[dict]:
    """Maia-3's likeliest moves and judgement for every position; kept, so a rerun is free."""
    into, out = HERE / f"{name}.in", HERE / f"{name}.jsonl"
    text = "".join(json.dumps(r) + "\n" for r in rows)
    if not out.exists() or into.read_text() != text:
        into.write_text(text)
        subprocess.run([sys.executable, str(ROOT / "agpl/maia_policy/maia_policy_batch.py"), str(into), str(out), "--top", "5",
                        "--workers", "2", "--", *players.maia_command(players.maia(1500) | {"device": "mps"}, 1)[1:]],
                       check=True, stderr=subprocess.DEVNULL)
    return [json.loads(line) for line in out.read_text().splitlines()]


def grow(lines: list[tuple], answers: list[dict]) -> list[tuple]:
    """Each line of moves, continued by the player's likeliest next moves. A finished line stays."""
    return [(root, elo, moves + [m]) for (root, elo, moves), a in zip(lines, answers) for m, _ in a["top"][:WIDTH]]


def judge(lines: list[tuple], name: str, fens: dict) -> tuple[list[dict], np.ndarray]:
    """Maia-3's answers, and its judgement of every line for the player who starts it."""
    value, playing = np.zeros(len(lines)), []
    for n, (root, elo, moves) in enumerate(lines):
        b = chess.Board(fens[root])
        for m in moves:
            b.push_uci(m)
        if b.is_game_over():
            value[n] = 0.5 if not b.is_checkmate() else float(len(moves) % 2)
        else:
            playing.append(n)
    got = ask([{"fen": fens[lines[n][0]], "moves": lines[n][2], "elo": lines[n][1]} for n in playing], name)
    answers = [{"top": []}] * len(lines)
    for n, a in zip(playing, got):
        answers[n], value[n] = a, a["value"] if len(lines[n][2]) % 2 == 0 else 1 - a["value"]
    return answers, value


def backed_up(tree: dict, line: tuple, depth: int) -> float:
    """What `line` (root, move, ...) is worth to the player who starts it, looking `depth`
    moves ahead in all. `tree` holds every line's value; each side picks its best."""
    moves = len(line) - 1
    nexts = tree["next"].get(line, []) if moves < depth else []
    if not nexts:
        return tree[line]
    return (min if moves % 2 else max)(backed_up(tree, n, depth) for n in nexts)


def main() -> None:
    z, after = np.load(FILE), candidates_after()
    sf, score, rating = z["sf"], win(z["score"]), z["rating"]
    gap = np.where(sf[:, 2] > 1, win(sf[:, 0]) - win(sf[:, 1]), 0)
    loss = np.maximum(win(sf[:, 0]), score.max(1))[:, None] - score
    signal, rng = gap * (1 - z["policy"][:, 0]), np.random.default_rng(0)
    groups = {}
    for e in SETTINGS:
        k = np.flatnonzero(rating == e)[:EACH]
        warned = k[np.argsort(-signal[k], kind="stable")[:round(WARNED * len(k) / MOVES)]]
        groups[e] = warned, rng.choice(k, ELSEWHERE, replace=False)
    pick = np.unique(np.concatenate([np.concatenate(g) for g in groups.values()]))
    fens, first, lines = {}, {}, []
    for i in map(int, pick):
        b = board_of(z["root"][i])
        fens[i] = b.fen()
        name = {}
        for m in list(b.legal_moves):
            b.push(m)
            name[bytes(pack(b))] = m.uci()
            b.pop()
        if not all(bytes(a) in name for a in after[i]):  # castling: packed positions leave out the right to
            continue
        first[i] = [name[bytes(a)] for a in after[i]]
        lines += [(i, int(rating[i]), [m]) for m in first[i]]
    roots, _ = judge([(i, int(rating[i]), []) for i in first], "look-0", fens)
    odds = {}
    for i, a in zip(first, roots):
        p = dict(map(tuple, a["top"]))
        odds[i] = np.array([p.get(m, 1e-9) for m in first[i]])
        odds[i] /= odds[i].sum()
    seen, tree = {}, {"next": {}}
    for depth in (1, 2, 3):
        answers, value = judge(lines, f"look-{depth}", fens)
        for (root, _, moves), v in zip(lines, value):
            tree[root, *moves] = v
            if depth > 1:
                tree["next"].setdefault((root, *moves[:-1]), []).append((root, *moves))
        for i, moves in first.items():
            seen[depth, i] = np.array([backed_up(tree, (i, m), depth) for m in moves])
        lines = grow(lines, answers)
    for e, (warned, other) in groups.items():
        warned, other = ([int(i) for i in g if int(i) in first] for g in (warned, other))
        print(f"\n{e}: moves ahead | trust | saved per warned move | at random positions | plays another move than before")
        for depth in (1, 2, 3):
            for t in (0.2, 0.1, 0.05, 0.02, 0):
                out = []
                for g in (warned, other):
                    save, moved = [], []
                    for i in g:
                        s = seen[depth, i]
                        q = odds[i] * np.exp((s - s.max()) / t) if t else (s == s.max()) * odds[i]
                        q /= q.sum()
                        save.append(((odds[i] - q) * loss[i]).sum())
                        moved.append(1 - np.minimum(q, odds[i]).sum())
                    out.append((np.mean(save), 1.96 * np.std(save) / len(save) ** 0.5, np.mean(moved)))
                (a, ea, ma), (b, eb, _) = out
                print(f"  {depth} | {t} | {a:.4f} ± {ea:.4f} | {b:.4f} ± {eb:.4f} | {ma:.0%}")
        print(f"  perfect choice of three: {np.mean([(odds[i] * loss[i]).sum() - loss[i].min() for i in warned]):.4f}")


if __name__ == "__main__":
    main()
