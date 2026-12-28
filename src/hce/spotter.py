"""How small can a network be that spots critical positions with 95% accuracy?

    python -m hce.spotter label 7          # Stockfish's lead in Lichess positions, kept; resumable; hours
    python -m hce.spotter train NAME ...   # networks of SHAPES, kept with their figures
    python -m hce.spotter                  # the table

Tycho, 28 December 2026. A position is critical when Stockfish's best move leads its second best
by LEAD in expected score. Only about 1 position in 16 is, so "never" would be right 94% of the
time. Accuracy therefore means both of these at once:

    caught        the share of critical positions that are flagged (what a miss costs)
    false alarms  the share of ordinary positions that are flagged

and "95%" is 95% caught with 5% false alarms. Training uses quick searches (NODES), whose answer is
turned into the chance that a search of 60,000 nodes calls the position critical. The test is the
15,000 positions of real classical games in hce.habits, labelled with 60,000 nodes. `clear` leaves
out positions with a lead between GREY and LEAD, where Stockfish itself often changes its mind.
"""

from __future__ import annotations

import json
import sys
import time
from multiprocessing import Pool

import numpy as np

from . import critical
from .config import ROOT, git_commit
from .critical import win
from .data import SPLITS, _save
from .io import atomic_write_text

NODES, LEAD, GREY = 5000, 0.20, 0.10
FROM, OUT, NETS = ROOT / "data/phase1", ROOT / "data/critical/leads", ROOT / "data/critical/spotters"
KINDS = ("root", "after0", "after1", "after2")


def positions(kind: str, shard: int) -> np.ndarray:
    z = np.load(FROM / f"lichess_{shard:04d}.npz")
    k = z["split"] == SPLITS.index("train")
    return z["root"][k] if kind == "root" else z["after"][k, int(kind[-1])]


def label_one(job: tuple[str, int]) -> str:
    from .moves_data import board_of
    kind, shard = job
    out = OUT / f"{kind}_{shard:04d}.npz"
    if not out.exists():
        critical.NODES = NODES
        rows = positions(kind, shard)
        got, ok, boards = np.zeros((len(rows), 2), np.int16), [], []
        for i, r in enumerate(rows):
            b = board_of(r)
            if r[:32].any() and b.is_valid() and b.legal_moves.count() > 1:
                ok.append(i)
                boards.append(b)
        if boards:
            got[ok] = [x[:2] for x in critical.leads(boards)]
        _save(out, cp=got)
    return out.name


def label(workers: int) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    shards = len(list(FROM.glob("lichess_*.npz")))
    jobs = [(k, s) for k in KINDS for s in range(shards) if not (OUT / f"{k}_{s:04d}.npz").exists()]
    t0 = time.time()
    with Pool(workers) as pool:
        for i, name in enumerate(pool.imap(label_one, jobs), 1):
            if i % 20 == 0:
                print(f"{i} of {len(jobs)}, {name}, {time.time() - t0:.0f} s", flush=True)


# name: ("dense", hidden layers) of Max's kind, or ("conv", channels, blocks): a residual network that slides
# the same small pattern detectors over the whole board, so it does far more with each memorised number
SHAPES = {"linear": ("dense",), "2 units": ("dense", 2), "4-4": ("dense", 4, 4), "16-16": ("dense", 16, 16), "64-32": ("dense", 64, 32),
          "256-32": ("dense", 256, 32), "1024-32": ("dense", 1024, 32), "4096-64": ("dense", 4096, 64),
          "conv 8x2": ("conv", 8, 2), "conv 16x3": ("conv", 16, 3), "conv 32x4": ("conv", 32, 4), "conv 64x6": ("conv", 64, 6),
          "conv 128x8": ("conv", 128, 8), "conv 192x12": ("conv", 192, 12)}
SEES = " with attacks"  # added to a name: the network is also told how many men of each kind attack each square


RAYS = ((0, 1), (0, -1), (1, 0), (-1, 0)), ((1, 1), (1, -1), (-1, 1), (-1, -1))
KNIGHT = ((1, 2), (2, 1), (-1, 2), (-2, 1), (1, -2), (2, -1), (-1, -2), (-2, -1))


def shift(x, up: int, right: int):
    """Boards [..., 8, 8] moved by some ranks and files; what leaves the board is gone."""
    import torch
    out = torch.zeros_like(x)
    a, b, c, d = max(up, 0), min(8 + up, 8), max(right, 0), min(8 + right, 8)
    out[..., a:b, c:d] = x[..., a - up:b - up, c - right:d - right]
    return out


def attacked(men):
    """How many men of each kind attack each square: from the 12 planes of men [n, 12, 8, 8] (own pawns
    first, own side moving up the board), 12 planes of attacks. A person reads these off the board."""
    import torch
    empty = (men.sum(1, keepdim=True) == 0).to(men)
    out = torch.zeros_like(men)
    for side, up in ((0, 1), (6, -1)):
        pawn, knight, king = men[:, side], men[:, side + 1], men[:, side + 5]
        out[:, side] = shift(pawn, up, 1) + shift(pawn, up, -1)
        out[:, side + 1] = sum(shift(knight, *k) for k in KNIGHT)
        out[:, side + 5] = sum(shift(king, *r) for r in (*RAYS[0], *RAYS[1]))
    for rays, kinds in ((RAYS[0], [3, 4, 9, 10]), (RAYS[1], [2, 4, 8, 10])):
        for ray in rays:
            x = men[:, kinds]
            for _ in range(7):
                x = shift(x, *ray)
                out[:, kinds] += x
                x = x * empty
    return out


def build(shape: tuple, sees: bool = False):
    import torch
    from torch import nn

    class Block(nn.Module):
        def __init__(self, c):
            super().__init__()
            self.a, self.b, self.n, self.m = nn.Conv2d(c, c, 3, padding=1, bias=False), nn.Conv2d(c, c, 3, padding=1, bias=False), nn.BatchNorm2d(c), nn.BatchNorm2d(c)

        def forward(self, x):
            return torch.relu(x + self.m(self.b(torch.relu(self.n(self.a(x))))))

    if shape[0] == "dense":
        sizes = (772 + 768 * sees, *shape[1:], 1)
        layers = [m for a, b in zip(sizes, sizes[1:]) for m in (nn.Linear(a, b), nn.ReLU())][:-1]
    else:
        _, c, blocks = shape
        layers = [nn.Unflatten(1, (16 + 12 * sees, 8, 8)), nn.Conv2d(16 + 12 * sees, c, 3, padding=1, bias=False), nn.BatchNorm2d(c), nn.ReLU(),
                  *(Block(c) for _ in range(blocks)), nn.Conv2d(c, 8, 1), nn.ReLU(), nn.Flatten(), nn.Linear(512, 64), nn.ReLU(), nn.Linear(64, 1)]
    model = nn.Sequential(*layers)
    nn.init.constant_(model[-1].bias, -2.7)
    return model


def inputs(rows, dense: bool, flip=None):
    """The board as the player to move sees it: 768 men on squares and 4 castling rights, or as 16 planes.
    With `flip`, some positions without castling rights are seen left to right, which changes nothing.
    Rows from `with_attacks` also give how many men of each kind attack each square."""
    import torch

    from .alarm import codes
    from .net import RIGHTS
    c = codes(rows, rows[:, 32] != 0)
    rights = torch.stack([(c[:, k] == kc) & (c[:, r] == rc) for k, kc, r, rc in RIGHTS], 1)
    index = torch.where(c > 0, (c - 1) * 64 + torch.arange(64, device=c.device), 768).long()
    x = torch.zeros(len(c), 769, device=c.device).scatter_(1, index, 1.0)[:, :768]
    if rows.shape[1] > 33:
        more = rows[:, 33:].int()
        x = torch.cat([x, torch.stack([more & 15, more >> 4], 2).flatten(1).to(x)], 1)
    if flip is not None:
        x = torch.where((flip & ~rights.any(1))[:, None], x.view(len(x), -1, 8, 8).flip(3).reshape(len(x), -1), x)
    rights = rights.to(x) if dense else rights.to(x).repeat_interleave(64, 1)
    return torch.cat([x[:, :768], rights, x[:, 768:]], 1)


def with_attacks(rows):
    """Packed positions with their attack counts behind them, two to a byte."""
    import torch
    out = []
    for i in range(0, len(rows), 16384):
        part = rows[i:i + 16384]
        n = attacked(inputs(part, True)[:, :768].view(-1, 12, 8, 8)).flatten(1).to(torch.uint8)
        out.append(torch.cat([part, n[:, 0::2] | n[:, 1::2] << 4], 1))
    return torch.cat(out)


def chance(lead: np.ndarray) -> np.ndarray:
    """The chance that 60,000 nodes call a position critical, from its lead after NODES, fitted on 12,000
    positions of other games that have both."""
    file = OUT.parent / "both.npz"
    if not file.exists():
        z = np.load(critical.FILE)
        with Pool(4) as pool:
            parts = pool.map(quick, [z["root"][i::24] for i in range(24)])
        got = np.zeros((len(z["root"]), 2), int)
        for i, p in enumerate(parts):
            got[i::24] = p
        _save(file, quick=got, full=z["sf"][:, :2])
    z = np.load(file)
    a, b = (win(z[k][:, 0]) - win(z[k][:, 1]) for k in ("quick", "full"))
    edges = np.array([-1, 0.01, 0.03, 0.05, 0.08, 0.11, 0.14, 0.17, 0.2, 0.24, 0.3, 0.4, 2])
    x = np.digitize(a, edges) - 1
    y = np.array([(b[x == i] >= LEAD).mean() for i in range(len(edges) - 1)])
    return np.maximum.accumulate(y)[np.digitize(lead, edges) - 1].astype(np.float32)


def quick(rows: np.ndarray) -> list:
    from .moves_data import board_of
    critical.NODES = NODES
    return [r[:2] for r in critical.leads([board_of(r) for r in rows])]


def training(most: int | None = None) -> tuple[np.ndarray, np.ndarray]:
    rows, leads = [], []
    for k in KINDS:
        for f in sorted(OUT.glob(f"{k}_*.npz")):
            cp = np.load(f)["cp"]
            rows.append(positions(k, int(f.stem[-4:])))
            leads.append(win(cp[:, 0]) - win(cp[:, 1]))
    return np.concatenate(rows)[:most], chance(np.concatenate(leads))[:most]


def test_set() -> tuple[np.ndarray, np.ndarray]:
    """Boards of the real games' labelled positions, and their leads after 60,000 nodes."""
    from .accuracy import labelled
    from .alarm import BOARDS
    i, lead = labelled({})
    return np.load(BOARDS)["before"][i], lead


def figures(score: np.ndarray, lead: np.ndarray) -> dict:
    """False alarms when 95% of critical positions are caught, and the most accurate balance of the two."""
    from .accuracy import accuracy
    y, out = lead >= LEAD, {}
    for name, k in (("all", np.ones(len(y), bool)), ("clear", y | (lead < GREY))):
        s, yes = score[k], y[k]
        cuts = np.quantile(s, np.linspace(0, 1, 2001))
        caught, alarms = np.array([(s[yes] >= c).mean() for c in cuts]), np.array([(s[~yes] >= c).mean() for c in cuts])
        both = np.minimum(caught, 1 - alarms).argmax()
        out[name] = {"ranking": round(float(accuracy(s, yes)[0]), 4), "false alarms at 95% caught": round(float(alarms[caught >= 0.95].min()), 4),
                     "both": round(float(min(caught[both], 1 - alarms[both])), 4)}
    return out


def train(name: str, rows, target, test, lead, dev: str, steps: int, batch: int, lr: float) -> dict:
    import torch
    torch.manual_seed(0)
    sees, shape = name.endswith(SEES), SHAPES[name.removesuffix(SEES)]
    dense, model = shape[0] == "dense", build(shape, sees).to(dev)
    opt = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=0.1 if dense else 0.05)
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, lr, total_steps=steps, pct_start=0.1)
    t0 = time.time()

    @torch.no_grad()
    def score():
        model.eval()
        got = torch.cat([model(inputs(test[i:i + 2000], dense))[:, 0] for i in range(0, len(test), 2000)]).cpu().numpy()
        model.train()
        return got
    for step in range(1, steps + 1):
        i = torch.randint(len(rows), (batch,), device=dev)
        x = inputs(rows[i], dense, torch.rand(batch, device=dev) < 0.5)
        loss = torch.nn.functional.binary_cross_entropy_with_logits(model(x)[:, 0], target[i])
        opt.zero_grad()
        loss.backward()
        opt.step()
        sched.step()
        if step % max(steps // 4, 1) == 0:
            print(f"{name} step {step} loss {loss.item():.4f} {time.time() - t0:.0f} s {figures(score(), lead)}", flush=True)
    size = sum(p.numel() for p in model.parameters())
    out = {"name": name, "numbers": size, "positions": len(rows), "steps": steps, "batch": batch, "lr": lr, "commit": git_commit(), **figures(score(), lead)}
    NETS.mkdir(parents=True, exist_ok=True)
    atomic_write_text(NETS / f"{name.replace(' ', '-')}-{len(rows)}.json", json.dumps(out) + "\n")
    torch.save(model.state_dict(), NETS / f"{name.replace(' ', '-')}-{len(rows)}.pt")
    return out


def train_all(names: list[str], most: int | None = None, passes: float = 8) -> None:
    import torch

    from .net import device
    dev, (rows, target), (test, lead) = device(), training(most), test_set()
    seen = {r.tobytes() for r in test}
    fresh = np.fromiter((r.tobytes() not in seen for r in rows), bool, len(rows))
    rows, target = torch.from_numpy(rows[fresh]).to(dev), torch.from_numpy(target[fresh]).to(dev)
    print(f"{len(rows)} positions, {float(target.mean()):.3f} critical", flush=True)
    test = torch.from_numpy(test).to(dev)
    for n in sorted(names, key=lambda n: n.endswith(SEES)):
        if n.endswith(SEES) and rows.shape[1] == 33:
            rows, test = with_attacks(rows), with_attacks(test)
        dense = SHAPES[n.removesuffix(SEES)][0] == "dense"
        batch, lr = (16384, 0.01) if dense else (2048, 0.004)
        train(n, rows, target, test, lead, dev, round(passes * len(rows) / batch), batch, lr)


def main() -> None:
    print("network | numbers to memorise | trained on | caught and ordinary both right | false alarms at 95% caught | the same, clear positions only: both | false alarms")
    for r in sorted((json.loads(f.read_text()) for f in NETS.glob("*.json")), key=lambda r: (r["positions"], r["numbers"])):
        print(f"{r['name']} | {r['numbers']:,} | {r['positions']:,} | {r['all']['both']:.1%} | {r['all']['false alarms at 95% caught']:.0%} | "
              f"{r['clear']['both']:.1%} | {r['clear']['false alarms at 95% caught']:.0%}")


if __name__ == "__main__":
    if sys.argv[1:2] == ["label"]:
        label(int(sys.argv[2]))
    elif sys.argv[1:2] == ["train"]:
        train_all([a for a in sys.argv[2:] if not a.isdigit()], next((int(a) for a in sys.argv[2:] if a.isdigit()), None))
    else:
        main()
