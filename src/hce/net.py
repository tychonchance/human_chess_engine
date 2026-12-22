"""Train Max Deutsch's network (773 -> 16 -> 16 -> 1) from Stockfish's evaluations.

    python -m hce.net weights/NAME.json ...      # designs of config/net.toml, by name

Targets, each switched on by the design's weights:

    score   the expected score of a position, from Stockfish's score of it
    rank    the order of each position's candidates, every pair weighted by how
            much their expected scores differ
    choice  the expected score given away by the choice that a whole 3 x 3
            calculation leads to (hce.data.pack_tree)
    static  the same for Max's own method: scoring the position right after each
            candidate, with no look at the replies
    moves   both score and rank over up to ten random moves from each position
            (hce.moves_data), which larger networks need to avoid overfitting
    deep    the expected score given away when the network's score of each candidate,
            after the likeliest reply, is added to material counted over 3 x 3 x 2

With `material`, the network learns only what material misses: every target but
`deep` is fitted by material plus the network. `add` says how it will be used: at
the end of every line (whole evaluator), or once per candidate (`deep`).

Half of every batch is seen with colours swapped, which doubles the data without
changing the network. The stored positions carry no castling rights, so training
infers them from kings and rooks on their home squares; in play they are exact.

The finished weights are rounded to whole numbers for hce.evaluators.SmallNet.
"""

from __future__ import annotations

import argparse
import json
import time
import tomllib
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import torch
import torch.nn.functional as F

from .config import ROOT, git_commit, stable_hash
from .data import SPLITS, UNSURE
from .evaluators import MaterialNet, SmallNet
from .io import atomic_write_text
from .train import MISSING, choice_losses, nominal_leaf, train_cfg

INPUTS = 773
PIECES = {"pawn": 100, "knight": 300, "bishop": 300, "rook": 500, "queen": 900}
VALUES = torch.tensor([0.0] + [s * v for s in (1, -1) for v in (*PIECES.values(), 0)])  # by piece code
FLIP = torch.tensor([sq ^ 56 for sq in range(64)])
SWAP = torch.tensor([0, 7, 8, 9, 10, 11, 12, 1, 2, 3, 4, 5, 6])  # the other colour's code
# (king square, king code, rook square, rook code), in SmallNet's order of rights
RIGHTS = ((4, 6, 7, 4), (4, 6, 0, 4), (60, 12, 63, 10), (60, 12, 56, 10))


def net_cfg() -> dict:
    return tomllib.loads((ROOT / "config/net.toml").read_text())


def device() -> str:
    return "mps" if torch.backends.mps.is_available() else "cpu"


class Net(torch.nn.Module):
    """hce.evaluators.SmallNet in floating point; output in log-odds, White's view."""

    def __init__(self, hidden=(16, 16), material=False):
        super().__init__()
        self.material = material
        h1, h2 = hidden
        self.w1 = torch.nn.Parameter(torch.randn(INPUTS, h1) * 0.1)
        self.b1 = torch.nn.Parameter(torch.zeros(h1))
        self.w2 = torch.nn.Parameter(torch.randn(h1, h2) * (2 / h1) ** 0.5)
        self.b2 = torch.nn.Parameter(torch.zeros(h2))
        self.w3 = torch.nn.Parameter(torch.randn(h2) * (1 / h2) ** 0.5)
        self.b3 = torch.nn.Parameter(torch.zeros(()))
        # What the 2nd and 3rd candidates must beat the first by, in pawns. Learned with
        # `deep` and `choice`; without it, tiny scores break material's many ties badly.
        self.order = torch.nn.Parameter(torch.tensor([0.3, 0.6]))

    def forward(self, rows: torch.Tensor, swap: torch.Tensor | None = None, alone=False) -> torch.Tensor:
        """`rows` are packed positions [n, 33]; where `swap` is set the position is seen
        with colours exchanged and the answer turned back. `alone` leaves out material."""
        b = rows[:, :32].int()
        codes = torch.stack([b & 15, b >> 4], 2).view(-1, 64)
        white = rows[:, 32] != 0
        if swap is not None:
            codes = torch.where(swap[:, None], SWAP.to(b.device)[codes[:, FLIP.to(b.device)]], codes)
            white = white ^ swap
        rights = torch.stack([(codes[:, k] == kc) & (codes[:, r] == rc) for k, kc, r, rc in RIGHTS], 1)
        # One column per input, plus one that empty squares all share. A product with
        # this matrix is far faster on a graphics chip than looking the weights up.
        index = torch.where(codes > 0, (codes - 1) * 64 + torch.arange(64, device=b.device), INPUTS).long()
        x = torch.zeros(len(rows), INPUTS + 1, dtype=self.w1.dtype, device=b.device).scatter_(1, index, 1.0)[:, :INPUTS]
        x[:, 768] = white.to(x.dtype)
        x[:, 769:] = rights.to(x.dtype)
        acc = self.b1 + x @ self.w1
        v = self.b3 + torch.relu(self.b2 + torch.relu(acc) @ self.w2) @ self.w3
        if self.material and not alone:
            v = v + VALUES.to(v)[codes.long()].sum(1) / train_cfg()["wdl_scale"]
        return v if swap is None else torch.where(swap, -v, v)


class Positions:
    """Packed positions with Stockfish's scores: fishtest, the candidates of Lichess
    positions, and whole calculations. Everything stays on the training device."""

    def __init__(self, split: str, dev: str, fraction: float = 1.0):
        s, d1, d2 = SPLITS.index(split), ROOT / "data/phase1", ROOT / "data/phase2"

        def load(folder, pattern, keys):
            files = sorted(folder.glob(pattern))
            parts = []
            for f in files[:max(1, round(len(files) * fraction))]:
                z = np.load(f)
                m = z["split"] == s
                parts.append([z[k][m] for k in keys])
            return [torch.from_numpy(np.concatenate(p)).to(dev) for p in zip(*parts)]
        self.fish = load(d1, "fishtest_*.npz", ("root", "score"))
        self.candidates = load(d1, "lichess_*.npz", ("after", "score", "policy"))
        self.moves = None
        if split == "train" and (files := sorted((ROOT / "data/phase3").glob("moves_*.npz"))):
            parts = [np.load(f) for f in files[:max(1, round(len(files) * fraction))]]
            self.moves = [torch.from_numpy(np.concatenate([z[k] for z in parts])).to(dev) for k in ("after", "score")]
        self.trees = load(d2, "calc_*.npz", ("leaf", "end", "score", "policy", "white", "rating"))
        files = sorted(d2.glob("calc_*.npz"))[:max(1, round(200 * fraction))]
        deep = np.concatenate([np.load(f.with_name(f.name.replace("calc", "deep")))["material"][np.load(f)["split"] == s] for f in files])
        self.trees.append(torch.from_numpy(deep).to(dev))


def signs(rows):
    """+1 where White is to move, else -1."""
    return torch.where(rows[..., 32] != 0, 1.0, -1.0)


def randomly(n, dev):
    return torch.rand(n, device=dev) < 0.5


def score_loss(model, rows, score, scale):
    v = model(rows, randomly(len(rows), rows.device)) * signs(rows)
    return F.binary_cross_entropy_with_logits(v, torch.sigmoid(score.float() / scale))


def candidate_values(model, after, swap=False):
    """[n, k] log-odds for the mover, right after each candidate."""
    flat = after.reshape(-1, 33)
    # Candidates of one position are seen from the same side.
    sw = randomly(len(after), after.device).repeat_interleave(after.shape[1]) if swap else None
    return (model(flat, sw) * -signs(flat)).view(after.shape[:2])


def rank_losses(model, after, score, scale):
    """(score loss, ranking loss) of the positions right after the candidates."""
    v, valid = candidate_values(model, after, swap=True), score != MISSING
    target = torch.sigmoid(score.float() / scale)
    bce = F.binary_cross_entropy_with_logits(v, target, reduction="none")
    a, b = torch.triu_indices(v.shape[1], v.shape[1], 1, device=v.device)
    gap = (target[:, a] - target[:, b]) * (valid[:, a] & valid[:, b])
    rank = (gap.abs() * F.softplus(-(v[:, a] - v[:, b]) * gap.sign() * scale / 100)).sum()
    weight = gap.abs().sum()
    return (bce * valid).sum() / valid.sum(), rank / weight


def handicap(model, v):
    """Candidate values in centipawns, after the first candidate's head start."""
    return v - 100 * torch.cat([model.order.new_zeros(1), model.order])


def deep_values(model, leaf, end, white, material, limit, swap=False):
    """Material over 3 x 3 x 2 plus the network's score after the likeliest reply."""
    flat = leaf[:, :, 0].reshape(-1, 33)
    sw = randomly(len(leaf), leaf.device).repeat_interleave(leaf.shape[1]) if swap else None
    v = model(flat, sw, alone=True).view(leaf.shape[:2]) * torch.where(white, 1.0, -1.0)[:, None] * train_cfg()["wdl_scale"]
    return material.float() + torch.where(end[:, :, 0] == 0, v.clamp(-limit, limit), 0.0)


def tree_values(model, leaf, end, white, swap=False):
    """Each candidate's value after the best reply, in centipawns for the player."""
    flat = leaf.reshape(-1, 33)
    sw = randomly(len(leaf), leaf.device).repeat_interleave(leaf.shape[1] * leaf.shape[2]) if swap else None
    v = model(flat, sw).view(end.shape) * torch.where(white, 1.0, -1.0)[:, None, None] * train_cfg()["wdl_scale"]
    for code, value in ((2, 0.0), (1, 3000.0), (-1, -3000.0), (3, 9999.0)):
        v = torch.where(end == code, value, v)
    return v.amin(2).clamp(-3000, 3000)


@torch.no_grad()
def evaluate(model, d: Positions, batch: int = 50_000, limit: float = 0.0) -> dict:
    """Held-out fit and choices. "Lost" is expected score given away against the best
    candidate, in points per 100 choices, at positions where a 1500 feels unsure."""
    scale = train_cfg()["wdl_scale"]

    def over(tensors, f):
        return torch.cat([f(*(t[s:s + batch] for t in tensors)) for s in range(0, len(tensors[0]), batch)]).cpu()
    rows, score = d.fish
    v = over([rows], lambda r: model(r) * signs(r))
    out = {"fishtest_loss": float(F.binary_cross_entropy_with_logits(v, torch.sigmoid(score.cpu().float() / scale)))}

    def choices(values, score, policy, prefix, keep):
        win = torch.sigmoid(score.float() / scale)
        lost, n = 100 * (win.amax(1, keepdim=True) - win), torch.arange(len(win))
        pick, sc = values.argmax(1), score.int()
        best = sc.amax(1)
        r = {"lost": lost[n, pick], "lost first": lost[:, 0], "best share": (best - sc[n, pick] <= 10).float(),
             "first best share": (best - sc[:, 0] <= 10).float()}
        out.update({f"{prefix} {k}": float(x[keep].mean()) for k, x in r.items()})
    after, score, policy = d.candidates
    v, score, policy = over([after], lambda a: candidate_values(model, a)), score.cpu(), policy.cpu()
    full = (score != MISSING).all(1)
    target = torch.sigmoid(score.float() / scale)
    out["score_loss"] = float(F.binary_cross_entropy_with_logits(v[full], target[full]))
    choices(v, score, policy, "static", full & (policy[:, 0] < UNSURE))
    leaf, end, score, policy, white, rating, deep = d.trees
    v = over([leaf, end, white], lambda *a: tree_values(model, *a))
    choices(v, score.cpu(), policy.cpu(), "replies", rating.cpu() == 1500)
    choices(v - 100 * F.pad(model.order.cpu(), (1, 0)), score.cpu(), policy.cpu(), "replies with order", rating.cpu() == 1500)
    if limit:
        ok = (rating == 1500) & (deep != MISSING).all(1)
        parts = [t[ok] for t in (leaf, end, white, deep)]
        choices(parts[3].cpu().float(), score[ok].cpu(), policy[ok].cpu(), "deep material", slice(None))
        choices(over(parts, lambda *a: handicap(model, deep_values(model, *a, limit))), score[ok].cpu(), policy[ok].cpu(), "deep", slice(None))
    return {k: round(x, 4) for k, x in out.items()}


def to_evaluator(model: Net, name: str, digits: int = 2, limit: float = 0.0) -> SmallNet:
    """Whole numbers of at most `digits` digits. A ReLU unit may be scaled up if
    whatever reads it is scaled down, so each unit uses the full range."""
    top = 10 ** digits - 1
    w1, b1, w2, b2, w3, b3 = (p.detach().cpu().double() for p in (model.w1, model.b1, model.w2, model.b2, model.w3, model.b3))
    c = top / w1.abs().amax(0).clamp(min=1e-9)
    w1, b1, w2 = w1 * c, b1 * c, w2 / c[:, None]
    d = top / w2.abs().amax(0).clamp(min=1e-9)
    w2, b2, w3 = w2 * d, b2 * d, w3 / d
    e = top / w3.abs().max()
    ints = [torch.round(x).long().tolist() for x in (w1, b1, w2, b2, w3 * e, b3 * e)]
    unit, kw = float(e / train_cfg()["wdl_scale"]), {"limit": limit} if limit else {}
    if model.material and not limit:  # used alone, so it needs material itself
        return MaterialNet(*ints, name=name, unit=unit, material={p: round(v * unit) for p, v in PIECES.items()})
    return SmallNet(*ints, name=name, unit=unit, **kw)


def from_evaluator(ev: SmallNet, material=False) -> Net:
    """The whole-number network as a model, to measure what rounding costs."""
    m = Net((len(ev.b1), len(ev.b2)), material)
    k = 1 / (ev.unit * train_cfg()["wdl_scale"])
    with torch.no_grad():
        for p, x, f in ((m.w1, ev.w1, 1), (m.b1, ev.b1, 1), (m.w2, ev.w2, 1), (m.b2, ev.b2, 1), (m.w3, ev.w3, k), (m.b3, ev.b3, k)):
            # Scale the layers down so that single precision holds the sums.
            p.copy_(torch.tensor(x, dtype=torch.float64) * f)
    return m


def with_order(m: Net, order: list[int]) -> Net:
    m.order.data = torch.tensor(order) / 100
    return m


def train(name: str, design: dict, d: Positions, val: Positions, dev: str, log=print) -> tuple[SmallNet, dict]:
    torch.manual_seed(design["seed"])
    model, scale, t0 = Net(design["hidden"], design["material"]).to(dev), train_cfg()["wdl_scale"], time.time()
    opt = torch.optim.AdamW(model.parameters(), lr=design["learning_rate"], weight_decay=design["weight_decay"])
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, design["learning_rate"], total_steps=design["steps"], pct_start=0.05)

    def pick(tensors, n):
        i = torch.randint(len(tensors[0]), (n,), device=dev)
        return [t[i] for t in tensors]
    n = design["batch"]
    if design["deep"]:
        ok = (d.trees[5] == 1500) & (d.trees[6] != MISSING).all(1)
        deep = [t[ok] for t in d.trees]
    for step in range(1, design["steps"] + 1):
        loss = design["fishtest"] * score_loss(model, *pick(d.fish, n), scale)
        if design["score"] or design["rank"]:
            after, score, _ = pick(d.candidates, n // 3)
            s, r = rank_losses(model, after, score, scale)
            loss = loss + design["score"] * s + design["rank"] * r
            if design["static"]:
                whole = (score != MISSING).all(1)
                v = candidate_values(model, after[whole], swap=True) * scale
                loss = loss + design["static"] * choice_losses(v, score[whole].float())[1]
        if design["moves"]:
            s, r = rank_losses(model, *pick(d.moves, n // 10), scale)
            loss = loss + design["moves"] * (s + r)
        if design["choice"]:
            leaf, end, score, _, white, _, _ = pick(d.trees, n // 9)
            s, c = choice_losses(handicap(model, tree_values(model, leaf, end, white, swap=True)), score.float())
            loss = loss + design["score"] * s + design["choice"] * c
        if design["deep"]:
            leaf, end, score, _, white, _, material = pick(deep, n // 3)
            v = deep_values(model, leaf, end, white, material, design["limit"], swap=True)
            loss = loss + design["deep"] * choice_losses(handicap(model, v), score.float(), scale=train_cfg()["deep_scale"])[1]
        opt.zero_grad()
        loss.backward()
        opt.step()
        sched.step()
        if step % (design["steps"] // 8) == 0:
            log(f"{name} step {step}, {time.time() - t0:.0f} s: {evaluate(model, val, limit=design['limit'])}")
    ev = to_evaluator(model, name, design["digits"], design["limit"])
    order = [round(100 * x) for x in model.order.tolist()]
    ev.nominal = nominal_leaf(ev, SimpleNamespace(a={"after": val.candidates[0][:300].cpu().numpy()}))
    report = {"float": evaluate(model, val, limit=design["limit"]),
              "integer": evaluate(with_order(from_evaluator(ev, design["material"]), order).to(dev), val, limit=design["limit"]), "order": order, "seconds": round(time.time() - t0)}
    log(f"{name} whole numbers: {report['integer']}")
    return ev, report


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("out", type=Path, nargs="+")
    ap.add_argument("--fraction", type=float, default=1.0)
    ap.add_argument("--steps", type=int)
    a = ap.parse_args()
    cfg, dev = net_cfg(), device()
    d, val = Positions("train", dev, a.fraction), Positions("val", dev)
    print({k: len(getattr(d, k)[0]) for k in ("fish", "candidates", "trees")}, "training rows", flush=True)
    for out in a.out:
        design = cfg["base"] | cfg["designs"][out.stem] | ({"steps": a.steps} if a.steps else {})
        ev, report = train(out.stem, design, d, val, dev, lambda *x: print(*x, flush=True))
        prov = {"commit": git_commit(), "config_hash": stable_hash([design, train_cfg()["wdl_scale"]]), "design": design,
                "data_hash": json.loads((ROOT / "data/phase1/manifest.json").read_text())["data_hash"]}
        out.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_text(out, json.dumps(ev.export() | {"report": report, "provenance": prov}) + "\n")
        print(f"wrote {out}", flush=True)


if __name__ == "__main__":
    main()
