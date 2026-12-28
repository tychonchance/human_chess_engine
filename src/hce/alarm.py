"""Algorithms that warn a player who is likely to go wrong, compared on real games.

    python -I -m hce.alarm read 6      # the boards before and after each real move, kept; minutes
    python -I -m hce.alarm nets        # networks of Max Deutsch's kind on the new target, kept
    python -I -m hce.alarm export      # weights/alarm-*.json, for the simulated players (hce.danger)
    python -I -m hce.alarm             # the table: accuracy, mistakes caught and time a move

Tycho, 28 December 2026: try Max's idea with a different target. His network scored positions.
Here the same network, and smaller and larger ones, learn from Stockfish's evaluations how
likely a player is to go wrong. Two targets:

    real       the move really played in a published game lost COSTLY or more (Lichess's Stockfish)
    expected   what a player of that rating loses on average: Stockfish's scores of Maia-3's three
               likeliest moves, weighted by its odds (1 million Lichess positions, hce.data)

Each algorithm works at one of two moments. Before choosing, it sees only the position. After
choosing, it sees the position that the intended move leads to, so it can ask "is this move safe?".
The second is a check on a move, not a warning about a position, and its accuracy is reported apart.
Every figure is from games that the algorithm was not fitted on. `nets` trains on the second target
only, which carried over to the real games better than training on real moves from other games.
"""

from __future__ import annotations

import json
import sys
import time
from multiprocessing import Pool

import chess
import numpy as np

from .accuracy import READ as PARTS_FILE
from .accuracy import FLAGS, MOVES, accuracy, crossed, flagged
from .config import ROOT, costs_cfg
from .danger import NETWORK, QUESTIONS
from .data import SPLITS, _save, pack, unpack
from .forcing import READ as ATTACKS_FILE
from .forcing import SHORT, mates, threats
from .habits import COSTLY, DIR, load, lost, pace
from .io import atomic_write_text
from .triggers import LEVEL, VALUE, attack_count

BOARDS, SCORES, FOLDS = DIR / "boards.npz", DIR / "nets.npz", 5
AFTER = ("captured", "gives check", "my men in danger", "the dearest in danger", "their captures", "their checks", "they threaten mate",
         "attacks after", "their men in danger", "queens")
SIZES = {"linear": (), "2 units": (2,), "4-4": (4, 4), "16-16": (16, 16), "64-32": (64, 32), "256-32": (256, 32)}


def board_facts(row: tuple[bytes, bytes]) -> tuple[bytes, bytes, list[int]]:
    b, m = chess.Board(row[0].decode()), chess.Move.from_uci(row[1].decode())
    us, a = b.turn, b.copy(stack=False)
    a.push(m)
    danger, legal = threats(a, not us), list(a.legal_moves)
    return pack(b), pack(a), [b.is_capture(m), a.is_check(), len(danger), max((VALUE[a.piece_type_at(s)] for s in danger), default=0),
                              sum(a.is_capture(x) for x in legal), sum(a.gives_check(x) for x in legal), mates(a, not us),
                              attack_count(a)[0], len(threats(a, us)), len(b.pieces(chess.QUEEN, True)) + len(b.pieces(chess.QUEEN, False))]


def read(workers: int) -> None:
    d = load()
    with Pool(workers) as pool:
        before, after, facts = zip(*pool.imap(board_facts, zip(d["fen"].tolist(), d["move"].tolist()), 2000))
    boards = [np.frombuffer(b"".join(x), np.uint8).reshape(-1, 33) for x in (before, after)]
    _save(BOARDS, before=boards[0], after=boards[1], facts=np.array(facts, np.int16))


def rows_known(d: dict) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Moves with a known time and loss, whether each was a costly mistake, and the fold of its game."""
    loss = lost(d)
    k = np.flatnonzero(~np.isnan(pace(d)) & ~np.isnan(loss))
    return k, loss[k] >= COSTLY, d["game"][k] % FOLDS


def codes(rows, me):
    """Piece codes [n, 64] as the player `me` (True for White) sees them: own men 1 to 6 from the near side."""
    import torch

    from .net import FLIP, SWAP
    b = rows[:, :32].int()
    c = torch.stack([b & 15, b >> 4], 2).view(-1, 64)
    return torch.where(me[:, None], c, SWAP.to(b.device)[c[:, FLIP.to(b.device)]])


class Alarm:
    """Max's network shape on the player's own view of the board: 768 men on squares, castling
    rights as in hce.net, and an output in log-odds of going wrong."""

    def __init__(self, hidden: tuple, dev: str, seed: int = 0):
        import torch
        torch.manual_seed(seed)
        sizes = (772, *hidden, 1)
        self.layers = [torch.nn.Linear(a, b).to(dev) for a, b in zip(sizes, sizes[1:])]
        with torch.no_grad():
            self.layers[0].weight.mul_(1.0 if hidden else 0.0)
            self.layers[-1].bias.fill_(-2.8)

    def parameters(self):
        return [p for x in self.layers for p in x.parameters()]

    def hidden(self, rows, me) -> list:
        """The values of each hidden layer, and first of all the inputs' if there is none."""
        import torch

        from .net import RIGHTS
        c = codes(rows, me)
        rights = torch.stack([(c[:, k] == kc) & (c[:, r] == rc) for k, kc, r, rc in RIGHTS], 1)
        index = torch.where(c > 0, (c - 1) * 64 + torch.arange(64, device=c.device), 768).long()
        x = torch.zeros(len(c), 769, device=c.device).scatter_(1, index, 1.0)[:, :768]
        out = [torch.cat([x, rights.to(x)], 1)]
        for layer in self.layers[:-1]:
            out.append(torch.relu(layer(out[-1])))
        return out[1:] or out

    def __call__(self, rows, me):
        return self.layers[-1](self.hidden(rows, me)[-1])[:, 0]


def expected(dev: str) -> dict:
    """Training positions of the second target: boards, the player's colour, and the chance of a costly loss."""
    import torch

    from .critical import win
    from .train import MISSING
    parts = []
    for f in sorted((ROOT / "data/phase1").glob("lichess_*.npz")):
        z = np.load(f)
        k = (z["split"] == SPLITS.index("train")) & (z["score"] != MISSING).all(1)
        parts.append([z[n][k] for n in ("root", "after", "score", "policy")])
    root, after, score, policy = (np.concatenate(p) for p in zip(*parts))
    w = win(score)
    bad, p = w.max(1, keepdims=True) - w >= COSTLY, policy / policy.sum(1, keepdims=True)
    me = root[:, 32] != 0
    return {"before": [torch.from_numpy(x).to(dev) for x in (root, me, (bad * p).sum(1).astype(np.float32), np.ones(len(root), np.float32))],
            "after": [torch.from_numpy(x).to(dev) for x in (after.reshape(-1, 33), me.repeat(3), bad.reshape(-1).astype(np.float32), p.reshape(-1).astype(np.float32) * 3)]}


def train(hidden: tuple, real: list | None, other: list | None, dev: str, steps: int, log=None, batch: int = 16384, lr: float = 0.01, decay: float = 0.1) -> Alarm:
    import torch
    model = Alarm(hidden, dev)
    opt = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=decay)
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, lr, total_steps=steps, pct_start=0.1)
    for step in range(1, steps + 1):
        loss = 0.0
        for data in (real, other):
            if data is not None:
                i = torch.randint(len(data[0]), (batch,), device=dev)
                rows, me, y, w = (t[i] for t in data)
                loss = loss + (w * torch.nn.functional.binary_cross_entropy_with_logits(model(rows, me), y, reduction="none")).mean()
        opt.zero_grad()
        loss.backward()
        opt.step()
        sched.step()
        if log and step % (steps // 5) == 0:
            log(step, loss.item(), model)
    return model


def nets(steps: int = 6000) -> None:
    """Trains every size on the expected target, which uses none of the real games, and keeps its
    answer for every real position. Boards that also occur in the real games are left out of training."""
    import torch

    from .net import device
    dev, d, z = device(), load(), np.load(BOARDS)
    k, y, _ = rows_known(d)
    other = expected(dev)
    seen = {r.tobytes() for r in z["before"][k]}
    out = dict(np.load(SCORES)) if SCORES.exists() else {}
    for when, sizes in (("before", SIZES), ("after", ("linear", "16-16"))):
        fresh = torch.from_numpy(np.fromiter((r.tobytes() not in seen for r in other[when][0].cpu().numpy()), bool)).to(dev)
        data = [t[fresh] for t in other[when]]
        rows, me = torch.from_numpy(z[when][k]).to(dev), torch.from_numpy(d["white"][k]).to(dev)
        for name in sizes:
            if f"{name} {when}" in out:
                continue
            t0, model = time.time(), train(SIZES[name], None, data, dev, steps)
            with torch.no_grad():
                got = torch.cat([model(rows[i:i + 50_000], me[i:i + 50_000]) for i in range(0, len(k), 50_000)]).cpu().numpy()
            out[f"{name} {when}"] = got
            out[f"weights {name} {when}"] = np.concatenate([p.detach().cpu().numpy().ravel() for p in model.parameters()])
            _save(SCORES, **out)
            print(f"{name} {when}: {accuracy(got, y)[0]:.1%}, {len(data[0])} positions, {time.time() - t0:.0f} s", flush=True)


def questions(d: dict, k: np.ndarray, facts: np.ndarray | None = None) -> tuple[dict, dict]:
    """What a person can ask of a position, and the seconds each answer takes. With `facts`, also
    what they can ask of the position after the move they mean to play."""
    c, parts, z = costs_cfg()["seconds"], np.load(PARTS_FILE)["parts"][k].astype(int), np.load(ATTACKS_FILE)
    glance, look, test = c["compare_branch"], c["scan_board"], c["test_pattern"]
    left = d["clock"][k] / np.maximum(41 - (d["ply"][k] // 2 + 1), 8)
    ask = {"level material": ((z["apart"][k] <= LEVEL).astype(int), glance), "attacks": (z["count"][k].astype(int), look + test * z["count"][k]),
           "half minutes a move left": (np.minimum(left // 30, 20).astype(int), glance), "men": (parts[:, 7], look),
           "in check": (parts[:, 0], 0), "just captured": (parts[:, 1], 0), "my captures": (parts[:, 5], look), "my checks": (parts[:, 6], look),
           "my men in danger": (parts[:, 2], look + test * parts[:, 8]), "men near my king": (parts[:, 4], look)}
    if facts is not None:
        ask |= {f"then {n}": (facts[:, j].astype(int), c["make_unmake_move"] + look) for j, n in enumerate(AFTER)}
    return {n: v for n, (v, _) in ask.items()}, {n: np.broadcast_to(t, len(k)) for n, (_, t) in ask.items()}


def tree(ask: dict, price: dict, y: np.ndarray, fit_on: np.ndarray, depth: int, least: int = 3000) -> tuple[np.ndarray, np.ndarray, list]:
    """Yes/no questions, each chosen to tell mistakes apart best after the ones before. Returns the share of
    mistakes at the end of each position's path, the seconds its questions take, and the paths with their
    mistakes in 40 moves."""
    names, x = list(ask), np.column_stack(list(ask.values()))
    share, cost, paths = np.zeros(len(y)), np.zeros(len(y)), []

    def spread(q, n):
        p = np.clip(q / n, 1e-9, 1 - 1e-9)
        return -n * (p * np.log(p) + (1 - p) * np.log(1 - p))

    def grow(at, depth, path, asked):
        t = at[fit_on[at]]
        best = (8.0, None, None)
        for j in range(x.shape[1] if depth else 0):
            values, inverse = np.unique(x[t, j], return_inverse=True)
            n, bad = np.cumsum(np.bincount(inverse))[:-1], np.cumsum(np.bincount(inverse, y[t]))
            total, bad = bad[-1], bad[:-1]
            ok = (n >= least) & (len(t) - n >= least)
            if ok.any():
                gain = np.where(ok, spread(total, len(t)) - spread(bad, np.maximum(n, 1)) - spread(total - bad, np.maximum(len(t) - n, 1)), 0)
                if gain.max() > best[0]:
                    best = float(gain.max()), j, values[gain.argmax() + 1]
        if best[1] is None:
            share[at] = (y[t].sum() + 1) / (len(t) + 18)
            paths.append((path, round(MOVES * (y[t].sum() + 1) / (len(t) + 18), 1)))
            return
        _, j, cut = best
        if names[j] not in asked:
            cost[at] += price[names[j]][at]
        for side, word in ((x[at, j] < cut, "under"), (x[at, j] >= cut, "at least")):
            grow(at[side], depth - 1, [*path, (names[j], word, int(cut))], asked | {names[j]})
    grow(np.arange(len(y)), depth, [], frozenset())
    return share, cost, paths


def folds(ask: dict, price: dict, y: np.ndarray, fold: np.ndarray, depth: int) -> tuple[np.ndarray, np.ndarray, list]:
    share, cost = np.zeros(len(y)), np.zeros(len(y))
    for f in range(FOLDS):
        a, b, paths = tree(ask, price, y, fold != f, depth)
        share[fold == f], cost[fold == f] = a[fold == f], b[fold == f]
    return share, cost, paths


def changed(d: dict, k: np.ndarray, boards: np.ndarray) -> np.ndarray:
    """How many of the network's inputs changed since the player's last turn: what a person must update."""
    old, new = (unpack(boards[i])[0] for i in (np.maximum(k - 2, 0), k))
    return ((old != new) * ((old > 0).astype(np.int8) + (new > 0))).sum(1)


def by_hand(name: str, when: str, scores: dict, inputs: np.ndarray, rows: np.ndarray, me: np.ndarray) -> float:
    """Seconds a move to run a network: keep the first layer's totals up to date, then work out the rest.
    A unit at zero passes nothing on, so its products are skipped (hce.evaluators.SmallNet)."""
    import torch
    c, hidden = costs_cfg()["seconds"], SIZES[name]
    change, term = c["recall_value"] + c["add_subtract"], c["recall_value"] + c["multiply"] + c["add_subtract"]
    total = inputs.mean() * max(hidden[0] if hidden else 1, 1) * change + sum(hidden) * c["compare_branch"] + c["compare_branch"]
    if hidden:
        model, flat = Alarm(hidden, "cpu"), scores[f"weights {name} {when}"]
        with torch.no_grad():
            for p in model.parameters():
                p.copy_(torch.from_numpy(flat[:p.numel()]).view(p.shape))
                flat = flat[p.numel():]
            on = [float((x > 0).float().sum(1).mean()) for x in model.hidden(torch.from_numpy(rows), torch.from_numpy(me))]
        total += sum(a * b for a, b in zip(on, (*hidden[1:], 1))) * term
    return total


def main() -> None:
    d, z, scores = load(), np.load(BOARDS), dict(np.load(SCORES))
    k, y, fold = rows_known(d)
    y1, speed, some = y.astype(float), pace(d)[k], np.random.default_rng(0).choice(len(k), 2000, replace=False)
    ask, price = questions(d, k)
    more, dearer = questions(d, k, z["facts"][k])
    low = ask["half minutes a move left"] < SHORT // 30
    inputs = changed(d, k, z["before"])
    rows, count = {}, ask["attacks"]
    cheap = 1 + ask["level material"] * (2 + 5 + 2 * np.minimum(count, 6 - 3 * low))
    rows["attack count"] = count + 10 * ask["level material"] + 3 * low, cheap.mean(), "before"
    for depth in (3, 4, 6):
        s, t, paths = folds(ask, price, y1, fold, depth)
        rows[f"up to {depth} questions"] = s, t.mean(), "before"
        if depth == 4:
            print("\n".join(["The 4 questions:", *(f"{', '.join(' '.join(map(str, q)) for q in p)}: {v} mistakes in 40 moves" for p, v in paths)]))
    s, t, _ = folds(more, dearer, y1, fold, 4)
    rows["up to 4 questions, also about the move"] = s, t.mean(), "after"
    for name in (n for n in scores if not n.startswith("weights")):
        size, when = name.rsplit(" ", 1)
        rows[f"network, {size}"+(", after the move" if when == "after" else "")] = (
            scores[name], by_hand(size, when, scores, inputs, z[when][k[some]], d["white"][k[some]]), when)
    print(f"\n{len(k)} real moves, {MOVES * y.mean():.1f} costly mistakes in 40.\n"
          "check | when | accuracy | caught by 10 flags in 40 moves | with own sense: accuracy | caught | seconds a move | hours in 40 moves")
    for name, (s, t, when) in ({"own sense alone": (speed, 0.0, "")} | rows).items():
        x = np.column_stack([speed, speed ** 2, low, (s - s.mean()) / s.std(), np.ones(len(k))]).astype(float)
        both = crossed(x, y1, d["game"][k])
        print(f"{name} | {when} | {accuracy(s, y)[0]:.1%} | {caught(s, y):.0%} | {accuracy(both, y)[0]:.1%} | {caught(both, y):.0%} | {t:.0f} | {t * MOVES / 3600:.1f}", flush=True)


def export() -> None:
    """The checks that the simulated players use, in whole numbers, to weights/alarm-*.json: up to 6 questions,
    without the one about time left (these players have no clock), and the 2-unit network."""
    d, scores = load(), np.load(SCORES)
    k, y, fold = rows_known(d)
    ask, price = questions(d, k)
    del ask["half minutes a move left"]
    s, t, _ = folds(ask, price, y.astype(float), fold, 6)
    print(f"6 questions without the clock: accuracy {accuracy(s, y)[0]:.1%}, {t.mean():.1f} s a move")
    _, _, paths = tree(ask, price, y.astype(float), np.ones(len(y), bool), 6)
    atomic_write_text(QUESTIONS, json.dumps({"seconds": round(t.mean(), 1), "paths": paths}) + "\n")
    flat, h = scores["weights 2 units before"], 2
    w, b, v, c = flat[:h * 772].reshape(h, 772), flat[h * 772:][:h], flat[-h - 1:-1], flat[-1]
    up = 99 / np.abs(w).max(1)
    v, top = v / up, 99 / np.abs(v / up).max()
    net = {"w": np.round(w * up[:, None]), "b": np.round(b * up), "v": np.round(v * top), "c": np.round(c * top)}
    some = np.random.default_rng(0).choice(len(k), 2000, replace=False)
    seconds = by_hand("2 units", "before", scores, changed(d, k, np.load(BOARDS)["before"]), np.load(BOARDS)["before"][k[some]], d["white"][k[some]])
    atomic_write_text(NETWORK, json.dumps({"seconds": round(seconds, 1), **{n: a.astype(int).tolist() for n, a in net.items()}}) + "\n")


def caught(s: np.ndarray, y: np.ndarray) -> float:
    return flagged(s.astype(float), FLAGS / MOVES)[y].mean()


if __name__ == "__main__":
    if sys.argv[1:2] == ["read"]:
        t = time.time()
        read(int(sys.argv[2]))
        print(f"{time.time() - t:.0f} s")
    elif sys.argv[1:] in (["nets"], ["export"]):
        {"nets": nets, "export": export}[sys.argv[1]]()
    else:
        main()
