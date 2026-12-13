"""Train an evaluator from the Phase 1 data.

    python -m hce.train tapered weights/tapered-p1.json [--data data/phase1] [--fraction 1.0]

Two targets (config/train.toml): the expected score of a position, and the
ranking of each position's candidates, where every pair counts by how much their
expected scores differ. Positions stay packed (33 bytes) in memory and are
unpacked batch by batch, so 11 million of them need well under 1 GB. Weights are
rounded to integers at the end; held-out results are reported before and after.
"""

from __future__ import annotations

import argparse
import json
import math
import time
import tomllib
from functools import cache
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F

from .config import ROOT, git_commit, stable_hash
from .data import SPLITS, unpack
from .evaluators import MAX_PHASE, PHASE, Tapered
from .io import atomic_write_text

MISSING = -32768


@cache
def train_cfg() -> dict:
    return tomllib.loads((ROOT / "config/train.toml").read_text())


class Lichess:
    """Positions after each scored candidate, with scores for the mover."""

    def __init__(self, folder: Path, split: str, fraction: float = 1.0):
        files = sorted(folder.glob("lichess_*.npz"))
        files = files[:max(1, math.ceil(len(files) * fraction))]
        parts = []
        for f in files:
            z = np.load(f)
            m = z["split"] == SPLITS.index(split)
            parts.append({k: z[k][m] for k in ("root", "after", "score", "policy", "rating")})
        self.a = {k: np.concatenate([p[k] for p in parts]) for k in parts[0]}

    def __len__(self):
        return len(self.a["score"])

    def batch(self, idx):
        """(codes [n*k, 64], sign [n*k] of the mover, scores [n, k], valid [n, k])."""
        after, score = self.a["after"][idx], self.a["score"][idx]
        codes, white_next = unpack(after.reshape(-1, 33))
        # The side to move after a candidate is the mover's opponent.
        return codes, np.where(white_next, -1.0, 1.0).astype(np.float32), score, score != MISSING


class Fishtest:
    def __init__(self, folder: Path, split: str, fraction: float = 1.0):
        files = sorted(folder.glob("fishtest_*.npz"))
        files = files[:max(1, math.ceil(len(files) * fraction))]
        parts = []
        for f in files:
            z = np.load(f)
            m = z["split"] == SPLITS.index(split)
            parts.append((z["root"][m], z["score"][m]))
        self.root = np.concatenate([p[0] for p in parts])
        self.score = np.concatenate([p[1] for p in parts])

    def __len__(self):
        return len(self.score)

    def batch(self, idx):
        codes, white = unpack(self.root[idx])
        return codes, np.where(white, 1.0, -1.0).astype(np.float32), self.score[idx].astype(np.float32)


class TaperedModel(torch.nn.Module):
    """hce.evaluators.Tapered in floating point; output in centipawns, White's view."""

    def __init__(self):
        super().__init__()
        start = torch.tensor([100.0, 300, 300, 500, 900, 0]).repeat_interleave(32)
        # Entry 192 is the empty square.
        self.mg = torch.nn.Parameter(torch.cat([start, torch.zeros(1)]))
        self.eg = torch.nn.Parameter(torch.cat([start, torch.zeros(1)]))
        index, sign, phase = np.full((13, 64), 192), np.zeros((13, 64), np.float32), np.zeros(13, np.float32)
        for code in range(1, 13):
            white, t = code <= 6, (code - 1) % 6
            phase[code] = PHASE[t + 1]
            for sq in range(64):
                index[code, sq] = t * 32 + Tapered.index(sq, white)
                sign[code, sq] = 1 if white else -1
        self.register_buffer("index", torch.tensor(index))
        self.register_buffer("sign", torch.tensor(sign))
        self.register_buffer("phase", torch.tensor(phase))

    def forward(self, codes: torch.Tensor) -> torch.Tensor:
        squares = torch.arange(64, device=codes.device)
        i, s = self.index[codes, squares], self.sign[codes, squares]
        phase = self.phase[codes].sum(1).clamp(max=MAX_PHASE) / MAX_PHASE
        return (self.mg[i] * s).sum(1) * phase + (self.eg[i] * s).sum(1) * (1 - phase)

    def penalty(self) -> torch.Tensor:
        total = 0.0
        for w in (self.mg, self.eg):
            t = w[:192].view(6, 8, 4)
            pieces, pawns = t[1:], t[0, 1:7]
            total = total + (pieces.diff(dim=1) ** 2).sum() + (pieces.diff(dim=2) ** 2).sum() \
                + (pawns.diff(dim=0) ** 2).sum() + (pawns.diff(dim=1) ** 2).sum()
        return total

    def to_evaluator(self, name: str) -> Tapered:
        def ints(w):
            t = w.detach().cpu()[:192].view(6, 32).round().int().tolist()
            t[0][:4] = t[0][28:] = [0] * 4   # no pawns on the first or last rank
            return t
        return Tapered(ints(self.mg), ints(self.eg), name)

    def load_evaluator(self, ev: Tapered) -> None:
        with torch.no_grad():
            for w, t in ((self.mg, ev.mg), (self.eg, ev.eg)):
                w[:192] = torch.tensor(t, dtype=torch.float32).flatten()


MODELS = {"tapered": TaperedModel}


def losses(model, li, fi=None) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
    """(score loss, ranking loss, fishtest score loss) for one batch of each."""
    scale = train_cfg()["wdl_scale"]
    codes, sign, score, valid = (torch.from_numpy(np.asarray(x)) for x in li)
    v = (model(codes.long()) * sign).view(score.shape) / scale
    target = torch.sigmoid(score.float() / scale)
    score_loss = F.binary_cross_entropy_with_logits(v[valid], target[valid])
    rank, weight = v.new_zeros(()), v.new_zeros(())
    for a in range(score.shape[1]):
        for b in range(a + 1, score.shape[1]):
            both = valid[:, a] & valid[:, b]
            gap = (target[:, a] - target[:, b])[both]
            d = (v[:, a] - v[:, b])[both]
            rank = rank + (gap.abs() * F.softplus(-d * gap.sign() * scale / 100)).sum()
            weight = weight + gap.abs().sum()
    rank = rank / weight.clamp(min=1e-6)
    fish = v.new_zeros(())
    if fi is not None:
        codes, sign, score = (torch.from_numpy(x) for x in fi)
        fish = F.binary_cross_entropy_with_logits(model(codes.long()) * sign / scale, torch.sigmoid(score / scale))
    return score_loss, rank, fish


@torch.no_grad()
def evaluate(model, lichess: Lichess, fishtest: Fishtest | None, batch: int = 32768) -> dict:
    """Held-out losses and candidate-ranking accuracy.

    `picks_best`: the evaluator's favourite among the candidates is within 10
    centipawns of the best of them, judged on the position right after each
    candidate. `intuition_best` is the same for the likeliest move. `critical`
    restricts both to positions where intuition loses 50 centipawns or more.
    """
    tot, n = np.zeros(3), 0
    ev_ok, in_ok, crit, ratings = [], [], [], []
    for s in range(0, len(lichess), batch):
        idx = np.arange(s, min(s + batch, len(lichess)))
        li = lichess.batch(idx)
        fi = fishtest.batch(np.arange(s % max(1, len(fishtest)), min(len(fishtest), s % len(fishtest) + batch))) if fishtest else None
        tot += np.array([float(x) for x in losses(model, li, fi)]) * len(idx)
        n += len(idx)
        codes, sign, score, valid = li
        v = (model(torch.from_numpy(codes).long()).numpy() * sign).reshape(score.shape)
        v = np.where(valid, v, -np.inf)
        sc = np.where(valid, score.astype(np.int32), -10**6)
        best, rows = sc.max(1), np.arange(len(sc))
        ev_ok.append(best - sc[rows, v.argmax(1)] <= 10)
        in_ok.append(best - sc[:, 0] <= 10)
        crit.append(best - sc[:, 0] >= 50)
        ratings.append(lichess.a["rating"][idx])
    ev_ok, in_ok, crit, ratings = map(np.concatenate, (ev_ok, in_ok, crit, ratings))
    out = {"score_loss": tot[0] / n, "rank_loss": tot[1] / n, "fishtest_loss": tot[2] / n, "positions": n,
           "picks_best": ev_ok.mean(), "intuition_best": in_ok.mean(),
           "critical_share": crit.mean(), "critical_picks_best": ev_ok[crit].mean()}
    for r in np.unique(ratings):
        out[f"picks_best_{r}"], out[f"intuition_best_{r}"] = ev_ok[ratings == r].mean(), in_ok[ratings == r].mean()
    return {k: round(float(v), 5) for k, v in out.items()}


def train(kind: str, folder: Path, name: str, fraction: float = 1.0, log=print):
    cfg = train_cfg()
    torch.manual_seed(cfg["seed"])
    rng = np.random.default_rng(cfg["seed"])
    model = MODELS[kind]()
    lichess, fishtest = Lichess(folder, "train", fraction), Fishtest(folder, "train", fraction)
    val = Lichess(folder, "val"), Fishtest(folder, "val")
    n = cfg["batch"] // 4
    steps = len(lichess) // n
    opt = torch.optim.Adam(model.parameters(), lr=cfg["learning_rate"])
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, steps * cfg["epochs"])
    log(f"{len(lichess)} Lichess and {len(fishtest)} fishtest training positions, {steps} steps an epoch")
    log(f"start: {evaluate(model, *val)}")
    t0 = time.time()
    for epoch in range(cfg["epochs"]):
        order, forder = rng.permutation(len(lichess)), rng.permutation(len(fishtest))
        for s in range(steps):
            fi = forder[(s * cfg["batch"]) % len(forder):][:cfg["batch"]]
            score, rank, fish = losses(model, lichess.batch(order[s * n:(s + 1) * n]), fishtest.batch(fi))
            loss = score + cfg["rank_weight"] * rank + cfg["fishtest_weight"] * fish + cfg["smoothness"] * model.penalty()
            opt.zero_grad()
            loss.backward()
            opt.step()
            sched.step()
        log(f"epoch {epoch + 1}, {time.time() - t0:.0f} s: {evaluate(model, *val)}")
    ev = model.to_evaluator(name)
    floating = evaluate(model, *val)
    model.load_evaluator(ev)
    integer = evaluate(model, *val)
    log(f"integers: {integer}")
    return ev, {"float": floating, "integer": integer, "train_positions": [len(lichess), len(fishtest)],
                "seconds": round(time.time() - t0)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("kind", choices=sorted(MODELS))
    ap.add_argument("out", type=Path)
    ap.add_argument("--data", type=Path, default=ROOT / "data" / "phase1")
    ap.add_argument("--fraction", type=float, default=1.0)
    a = ap.parse_args()
    ev, report = train(a.kind, a.data, a.out.stem, a.fraction)
    manifest = a.data / "manifest.json"
    prov = {"commit": git_commit(), "config_hash": stable_hash(train_cfg()), "seed": train_cfg()["seed"],
            "data_hash": json.loads(manifest.read_text())["data_hash"] if manifest.exists() else None}
    atomic_write_text(a.out, json.dumps(ev.export() | {"report": report, "provenance": prov}) + "\n")
    print(f"wrote {a.out}")


if __name__ == "__main__":
    main()
