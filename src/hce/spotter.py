"""How small can a network be that spots critical positions with 95% accuracy?

    python -m hce.spotter label 7          # Stockfish's lead in Lichess positions, kept; resumable; hours
    python -m hce.spotter train NAME ...   # networks of SHAPES, kept with their figures
    python -m hce.spotter others 4         # strong players, Maia-3 and short Stockfish searches on the same test
    python -m hce.spotter                  # the table
    python -m hce.spotter size             # sums for one position, and a rough guess at the size 95% would need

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
from .config import ROOT, costs_cfg, git_commit
from .critical import win
from .data import SPLITS, _save
from .io import atomic_write_text

NODES, LEAD, GREY = 5000, 0.20, 0.10
FROM, OUT, NETS = ROOT / "data/phase1", ROOT / "data/critical/leads", ROOT / "data/critical/spotters"
LOOKS = (50, 200, 1000, 5000, 20000)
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
          "conv 128x8": ("conv", 128, 8), "conv 192x12": ("conv", 192, 12),
          # "loop" uses one block again and again, so it has few numbers to memorise but as many sums
          "loop 16x6": ("loop", 16, 6), "loop 32x8": ("loop", 32, 8), "loop 64x8": ("loop", 64, 8), "loop 128x10": ("loop", 128, 10)}
SAVE = 2000  # steps between savings, from which an interrupted training carries on
EXTRA = 0.5  # weight of learning the score and the lead as well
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

    class Loop(nn.Module):
        """One block, used `times` times, then the average and the highest of each channel over the board."""
        def __init__(self, c, times):
            super().__init__()
            self.a, self.b = nn.Conv2d(c, c, 3, padding=1, bias=False), nn.Conv2d(c, c, 3, padding=1, bias=False)
            self.n, self.m = (nn.ModuleList(nn.BatchNorm2d(c) for _ in range(times)) for _ in range(2))

        def forward(self, x):
            for n, m in zip(self.n, self.m):
                x = torch.relu(x + m(self.b(torch.relu(n(self.a(x))))))
            return torch.cat([x.mean((2, 3)), x.amax((2, 3))], 1)

    if shape[0] == "dense":
        sizes = (772 + 768 * sees, *shape[1:], 3)
        layers = [m for a, b in zip(sizes, sizes[1:]) for m in (nn.Linear(a, b), nn.ReLU())][:-1]
    else:
        kind, c, blocks = shape
        layers = [nn.Unflatten(1, (16 + 12 * sees, 8, 8)), nn.Conv2d(16 + 12 * sees, c, 3, padding=1, bias=False), nn.BatchNorm2d(c), nn.ReLU()]
        layers += [Loop(c, blocks), nn.Linear(2 * c, 32), nn.ReLU(), nn.Linear(32, 3)] if kind == "loop" else [
            *(Block(c) for _ in range(blocks)), nn.Conv2d(c, 8, 1), nn.ReLU(), nn.Flatten(), nn.Linear(512, 64), nn.ReLU(), nn.Linear(64, 3)]
    model = nn.Sequential(*layers)
    model[-1].bias.data = torch.tensor([-2.7, 0.0, 0.0])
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
    out = torch.empty((len(rows), 33 + 384), dtype=torch.uint8, device=rows.device)
    for i in range(0, len(rows), 16384):
        part = rows[i:i + 16384]
        n = attacked(inputs(part, True)[:, :768].view(-1, 12, 8, 8)).flatten(1).to(torch.uint8)
        out[i:i + 16384, :33], out[i:i + 16384, 33:] = part, n[:, 0::2] | n[:, 1::2] << 4
    return out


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
    """Positions, and for each the chance that it's critical, the best move's expected score and its lead.
    The last two only help the network to learn: a critical position is rare, a score comes with every one."""
    rows, scores = [], []
    for k in KINDS:
        for f in sorted(OUT.glob(f"{k}_*.npz")):
            cp = np.load(f)["cp"]
            rows.append(positions(k, int(f.stem[-4:])))
            scores.append(win(cp))
    best = np.concatenate(scores)[:most]
    lead = best[:, 0] - best[:, 1]
    return np.concatenate(rows)[:most], np.stack([chance(lead), best[:, 0], lead], 1).astype(np.float32)


def test_set() -> tuple[np.ndarray, np.ndarray]:
    """Boards of the real games' labelled positions, and their leads after 60,000 nodes."""
    from .accuracy import labelled
    from .alarm import BOARDS
    i, lead = labelled({})
    return np.load(BOARDS)["before"][i], lead


def quiet() -> np.ndarray:
    """Which test positions are not forced: the opponent's last move wasn't a check, capture, promotion or threat."""
    file = OUT.parent / "quiet.npz"
    if not file.exists():
        from .forcing import free
        from .habits import load
        _save(file, quiet=~free(load())[2].astype(bool))
    return np.load(file)["quiet"]


def figures(score: np.ndarray, lead: np.ndarray, free: np.ndarray | None = None) -> dict:
    """False alarms when 95% of critical positions are caught, and the most accurate balance of the two.
    `clear` leaves out the leads between GREY and LEAD, and `quiet` the forced positions (given in `free`)."""
    from .accuracy import accuracy
    y, out = lead >= LEAD, {}
    for name, k in (("all", np.ones(len(y), bool)), ("clear", y | (lead < GREY)), *([("quiet", free)] if free is not None else [])):
        s, yes = score[k], y[k]
        cuts = np.quantile(s, np.linspace(0, 1, 2001))
        caught, alarms = np.array([(s[yes] >= c).mean() for c in cuts]), np.array([(s[~yes] >= c).mean() for c in cuts])
        both = np.minimum(caught, 1 - alarms).argmax()
        out[name] = {"ranking": round(float(accuracy(s, yes)[0]), 4), "false alarms at 95% caught": round(float(alarms[caught >= 0.95].min()), 4),
                     "both": round(float(min(caught[both], 1 - alarms[both])), 4)}
    return out


def lichess_test() -> tuple[np.ndarray, np.ndarray]:
    """Positions of other Lichess games, labelled with 60,000 nodes: the same kind as those trained on."""
    z = np.load(critical.FILE)
    return z["root"], win(z["sf"][:, 0]) - win(z["sf"][:, 1])


def again(name: str, positions: int) -> dict:
    """The figures of a trained network on both tests."""
    import torch

    from .net import device
    dev, sees, shape = device(), name.endswith(SEES), SHAPES[name.removesuffix(SEES)]
    model = build(shape, sees).to(dev)
    model.load_state_dict(torch.load(NETS / f"{name.replace(' ', '-')}-{positions}.pt", map_location=dev))
    model.eval()
    out = {}
    with torch.no_grad():
        for test, (rows, lead) in (("real games", test_set()), ("Lichess", lichess_test())):
            rows = torch.from_numpy(rows).to(dev)
            rows = with_attacks(rows) if sees else rows
            got = torch.cat([model(inputs(rows[i:i + 2000], shape[0] == "dense"))[:, 0] for i in range(0, len(rows), 2000)]).cpu().numpy()
            out[test] = figures(got, lead, quiet() if test == "real games" else None)
    return out


def train(name: str, rows, target, test, lead, dev: str, steps: int, batch: int, lr: float) -> dict:
    import torch
    torch.manual_seed(0)
    sees, shape = name.endswith(SEES), SHAPES[name.removesuffix(SEES)]
    dense, model = shape[0] == "dense", build(shape, sees).to(dev)
    opt = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=0.1 if dense else 0.05)
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, lr, total_steps=steps, pct_start=0.1)
    file = NETS / f"{name.replace(' ', '-')}-{len(rows)}"
    NETS.mkdir(parents=True, exist_ok=True)
    half, first, spent, t0 = file.with_suffix(".half"), 1, 0.0, time.time()
    if half.exists():  # carry on after an interruption
        z = torch.load(half, map_location=dev)
        model.load_state_dict(z["model"])
        opt.load_state_dict(z["opt"])
        sched.load_state_dict(z["sched"])
        first, spent = z["step"] + 1, z["spent"]
    bce = torch.nn.functional.binary_cross_entropy_with_logits

    @torch.no_grad()
    def score():
        model.eval()
        got = torch.cat([model(inputs(test[i:i + 2000], dense))[:, 0] for i in range(0, len(test), 2000)]).cpu().numpy()
        model.train()
        return got
    for step in range(first, steps + 1):
        i = torch.randint(len(rows), (batch,), device=dev)
        x = inputs(rows[i], dense, torch.rand(batch, device=dev) < 0.5)
        out, y = model(x), target[i]
        loss = bce(out[:, 0], y[:, 0])
        opt.zero_grad()
        (loss + EXTRA * (bce(out[:, 1], y[:, 1]) + 10 * ((out[:, 2] - y[:, 2]) ** 2).mean())).backward()
        torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
        opt.step()
        sched.step()
        if step % max(steps // 8, 1) == 0:
            print(f"{name} step {step} of {steps} loss {loss.item():.4f} {spent + time.time() - t0:.0f} s {figures(score(), lead)['all']}", flush=True)
        if step % SAVE == 0:
            torch.save({"model": model.state_dict(), "opt": opt.state_dict(), "sched": sched.state_dict(), "step": step,
                        "spent": spent + time.time() - t0}, half.with_suffix(".tmp"))
            half.with_suffix(".tmp").replace(half)
    size = sum(p.numel() for p in model.parameters())
    out = {"name": name, "numbers": size, "positions": len(rows), "steps": steps, "batch": batch, "lr": lr, "commit": git_commit(), **figures(last := score(), lead, quiet())}
    np.save(file.with_suffix(".npy"), last)
    torch.save(model.state_dict(), file.with_suffix(".pt"))
    atomic_write_text(file.with_suffix(".json"), json.dumps(out) + "\n")
    half.unlink(missing_ok=True)
    return out


def train_all(names: list[str], most: int | None = None, passes: float = 8) -> None:
    import torch

    from .net import device
    dev, (rows, target), (test, lead) = device(), training(most), test_set()
    seen = {r.tobytes() for r in test}
    fresh = np.fromiter((r.tobytes() not in seen for r in rows), bool, len(rows))
    rows, target = torch.from_numpy(rows[fresh]).to(dev), torch.from_numpy(target[fresh]).to(dev)
    print(f"{len(rows)} positions, {float(target[:, 0].mean()):.3f} critical", flush=True)
    test = torch.from_numpy(test).to(dev)
    for n in sorted(names, key=lambda n: n.endswith(SEES)):
        if n.endswith(SEES) and rows.shape[1] == 33:
            rows, test = with_attacks(rows), with_attacks(test)
        dense = SHAPES[n.removesuffix(SEES)][0] == "dense"
        batch, lr = (16384, 0.01) if dense else (2048, 0.004)
        train(n, rows, target, test, lead, dev, round(passes * len(rows) / batch), batch, lr)


def quick_leads(job: tuple[int, np.ndarray]) -> np.ndarray:
    nodes, rows = job
    from .moves_data import board_of
    critical.NODES = nodes
    got = win([r[:2] for r in critical.leads([board_of(r) for r in rows])])
    return got[:, 0] - got[:, 1]


def others(workers: int) -> None:
    """How well strong players' own sense, Maia-3 and short Stockfish searches do on the same test. Kept."""
    from .accuracy import pace
    from .habits import ODDS, load, sample
    (rows, lead), d = test_set(), load()
    from .accuracy import labelled
    i = labelled(d)[0]
    maia = {int(j): json.loads(line)["top"][0][1] for j, line in zip(sample(d), open(ODDS))}
    out, slow = {}, pace(d)[i]
    k = ~np.isnan(slow)
    free = quiet()
    out["strong players, by how fast they moved"] = figures(-slow[k], lead[k], free[k])
    out["Maia-3 (how sure it is of one move)"] = figures(np.array([maia[j] for j in i]), lead, free)
    with Pool(workers) as pool:
        for nodes in LOOKS:
            got = np.empty(len(rows))
            for n, part in enumerate(pool.imap(quick_leads, [(nodes, rows[n::60]) for n in range(60)])):
                got[n::60] = part
            out[f"Stockfish, {nodes:,} positions searched"] = figures(got, lead, free)
            print(nodes, out[f"Stockfish, {nodes:,} positions searched"], flush=True)
    atomic_write_text(OUT.parent / "others.json", json.dumps(out, indent=1) + "\n")


def sums(name: str, rows: np.ndarray, weights=None) -> float:
    """Multiplications for one position, on average, leaving out those by zero, as a person would."""
    import torch
    from torch import nn
    sees, shape = name.endswith(SEES), SHAPES[name.removesuffix(SEES)]
    model, total = build(shape, sees).eval(), []
    if weights:
        model.load_state_dict(torch.load(weights, map_location="cpu"))

    def count(layer, given, _):
        some = (given[0] != 0).float()
        total.append(some.sum() * layer.out_features if isinstance(layer, nn.Linear) else
                     nn.functional.conv2d(some, torch.ones(layer.weight.shape), padding=layer.padding).sum())
    for layer in model.modules():
        if isinstance(layer, (nn.Linear, nn.Conv2d)):
            layer.register_forward_hook(count)
    rows = torch.from_numpy(rows)
    with torch.no_grad():
        model(inputs(with_attacks(rows) if sees else rows, shape[0] == "dense"))
    return float(sum(total)) / len(rows)


def apart(both: float) -> float:
    """How far apart a network's scores for critical and ordinary positions are, in standard deviations, when it
    gets this share of both right. Unlike the share itself, this can grow steadily all the way to 100%."""
    from statistics import NormalDist
    return 2 * NormalDist().inv_cdf(both)


def estimate() -> None:
    """Fits the sliding networks' accuracy to their size and the positions they learnt from, and carries the
    line on to 95%. That is far outside what was measured, so it's a rough guess and not a bound."""
    got = [json.loads(f.read_text()) for f in NETS.glob("*.json")]
    got = [r for r in got if r["name"].startswith(("conv", "loop")) and r["name"].endswith(SEES) and r["positions"] > 500_000]
    x = np.array([[1, np.log10(r["numbers"]), np.log10(r["positions"])] for r in got])
    y = np.array([apart(r["all"]["both"]) for r in got])
    size, data = np.log10(max(r["numbers"] for r in got)), np.log10(max(r["positions"] for r in got))

    def fit(k):
        a, b, c = np.linalg.lstsq(x[k], y[k], rcond=None)[0]
        short = apart(0.95) - (a + b * size + c * data)
        return b, c, size + short / b, size + short / (b + c)
    every = np.arange(len(got))
    rng, tries = np.random.default_rng(0), []
    while len(tries) < 2000:
        k = rng.choice(every, len(every))
        if np.linalg.matrix_rank(x[k]) == 3:
            tries.append(fit(k))
    print(f"\n{len(got)} sliding networks. Distance now {y.max():.2f}, needed {apart(0.95):.2f}")
    for what, now, low, high in zip(("gain from ten times the numbers", "gain from ten times the positions", "log10 of the numbers needed, positions unchanged",
                                     "log10 of the numbers needed, positions growing as fast"), fit(every), *np.quantile(tries, (0.025, 0.975), axis=0)):
        print(f"{what}: {now:.2f} ({low:.2f} to {high:.2f})")


def size() -> None:
    rows, seconds = test_set()[0][:300], costs_cfg()["seconds"]
    print("network | numbers | multiplications for one position | hours by hand, with one addition each")
    for r in sorted((json.loads(f.read_text()) for f in NETS.glob("*.json")), key=lambda r: r["numbers"]):
        if r["positions"] > 1_000_000:
            n = sums(r["name"], rows, NETS / f"{r['name'].replace(' ', '-')}-{r['positions']}.pt")
            print(f"{r['name']} | {r['numbers']:,} | {n:,.0f} | {n * (seconds['multiply'] + seconds['add_subtract']) / 3600:,.1f}")
    estimate()


def main() -> None:
    print("network | numbers to memorise | trained on | caught and ordinary both right | false alarms at 95% caught | the same, clear positions only: both | false alarms")
    for r in sorted((json.loads(f.read_text()) for f in NETS.glob("*.json")), key=lambda r: (r["positions"], r["numbers"])):
        print(f"{r['name']} | {r['numbers']:,} | {r['positions']:,} | {r['all']['both']:.1%} | {r['all']['false alarms at 95% caught']:.0%} | "
              f"{r['clear']['both']:.1%} | {r['clear']['false alarms at 95% caught']:.0%}")


if __name__ == "__main__":
    if sys.argv[1:2] == ["label"]:
        label(int(sys.argv[2]))
    elif sys.argv[1:2] == ["others"]:
        others(int(sys.argv[2]))
    elif sys.argv[1:2] == ["train"]:
        train_all([a for a in sys.argv[2:] if not a.isdigit()], next((int(a) for a in sys.argv[2:] if a.isdigit()), None))
    elif sys.argv[1:2] == ["size"]:
        size()
    else:
        main()
