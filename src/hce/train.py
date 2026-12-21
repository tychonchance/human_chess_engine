"""Train an evaluator from the Phase 1 data.

    python -m hce.train tapered weights/tapered-p1.json [--data data/phase1] [--fraction 1.0]
    python -m hce.train linear weights/NAME.json     # a design of config/linear.toml, by name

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
from collections import Counter
from functools import cache, cached_property
from pathlib import Path

import chess
import numpy as np
import torch
import torch.nn.functional as F

from . import features
from .config import ROOT, git_commit, stable_hash
from .data import SPLITS, UNSURE, unpack
from .evaluators import MAX_PHASE, PHASE, Tapered
from .io import atomic_write_text
from .linear import HEADS, STAGES, Linear
from .results_data import FILE as RESULTS_FILE

MISSING = -32768


@cache
def train_cfg() -> dict:
    return tomllib.loads((ROOT / "config/train.toml").read_text())


def feature_rows(file: Path, rows: np.ndarray, name: str) -> np.ndarray:
    """hce.features.matrix of packed positions, cached beside the data."""
    cache_file = file.parent / "features" / f"{file.stem}-{name}-{FEATURES_HASH}.npy"
    if not cache_file.exists():
        cache_file.parent.mkdir(exist_ok=True)
        tmp = cache_file.with_name("." + cache_file.name)
        np.save(tmp, features.matrix(*unpack(rows)))
        tmp.replace(cache_file)
    return np.load(cache_file)


FEATURES_HASH = stable_hash(Path(features.__file__).read_text())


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
            k = z["after"].shape[1]
            parts[-1]["features"] = feature_rows(f, z["after"].reshape(-1, 33), "after").reshape(len(m), k, -1)[m]
        self.a = {k: np.concatenate([p[k] for p in parts]) for k in parts[0]}

    def __len__(self):
        return len(self.a["score"])

    def batch(self, idx):
        """((codes [n*k, 64], features), sign [n*k] of the mover, scores [n, k], valid [n, k])."""
        after, score = self.a["after"][idx], self.a["score"][idx]
        codes, white_next = unpack(after.reshape(-1, 33))
        # The side to move after a candidate is the mover's opponent.
        x = codes, self.a["features"][idx].reshape(len(codes), -1)
        return x, np.where(white_next, -1.0, 1.0).astype(np.float32), score, score != MISSING


class Fishtest:
    def __init__(self, folder: Path, split: str, fraction: float = 1.0):
        files = sorted(folder.glob("fishtest_*.npz"))
        files = files[:max(1, math.ceil(len(files) * fraction))]
        parts = []
        for f in files:
            z = np.load(f)
            m = z["split"] == SPLITS.index(split)
            parts.append((z["root"][m], z["score"][m], feature_rows(f, z["root"], "root")[m]))
        self.root = np.concatenate([p[0] for p in parts])
        self.score = np.concatenate([p[1] for p in parts])
        self.features = np.concatenate([p[2] for p in parts])

    def __len__(self):
        return len(self.score)

    def batch(self, idx):
        codes, white = unpack(self.root[idx])
        return (codes, self.features[idx]), np.where(white, 1.0, -1.0).astype(np.float32), self.score[idx].astype(np.float32)


class Trees:
    """Whole 3 x 3 calculations (hce.data.pack_tree): every quiet end position, and
    Stockfish's scores of the three candidates."""

    def __init__(self, folder: Path, split: str, fraction: float = 1.0, rating: int | None = None):
        files = sorted(folder.glob("calc_*.npz"))
        files = files[:max(1, math.ceil(len(files) * fraction))]
        parts = []
        for f in files:
            z = np.load(f)
            m = z["split"] == SPLITS.index(split)
            if rating:
                m = m & (z["rating"] == rating)
            parts.append({k: z[k][m] for k in ("leaf", "end", "score", "policy", "rating", "white")})
            parts[-1]["features"] = feature_rows(f, z["leaf"].reshape(-1, 33), "leaf").reshape(*z["end"].shape, -1)[m]
        self.a = {k: np.concatenate([p[k] for p in parts]) for k in parts[0]}

    def __len__(self):
        return len(self.a["score"])

    def values(self, model, idx) -> torch.Tensor:
        """Each candidate's value after the best reply, centipawns for the player."""
        end = torch.from_numpy(self.a["end"][idx])
        codes, _ = unpack(self.a["leaf"][idx].reshape(-1, 33))
        sign = torch.from_numpy(np.where(self.a["white"][idx], 1.0, -1.0).astype(np.float32))[:, None, None]
        v = model(*tensors((codes, self.a["features"][idx].reshape(len(codes), -1)))).view(end.shape) * sign
        v = torch.where(end == 0, v, torch.where(end == 2, 0.0, torch.where(end == 1, 3000.0, torch.where(end == -1, -3000.0, 9999.0))))
        return v.amin(2).clamp(-3000, 3000)


class Deep:
    """Material counted at the end of deep lines (hce.data.pack_deep), to which a
    design adds one score per candidate: the quiet position after the opponent's
    likeliest reply. 1500 players only."""

    def __init__(self, folder: Path, split: str, fraction: float = 1.0):
        files = sorted(folder.glob("calc_*.npz"))
        files = files[:max(1, math.ceil(len(files) * fraction))]
        parts = []
        for f in files:
            z, material = np.load(f), np.load(f.with_name(f.name.replace("calc", "deep")))["material"]
            m = (z["split"] == SPLITS.index(split)) & (material[:, 0] != MISSING)
            x = feature_rows(f, z["leaf"].reshape(-1, 33), "leaf").reshape(*z["end"].shape, -1)
            parts.append({"leaf": z["leaf"][m][:, :, 0], "end": z["end"][m][:, :, 0], "features": x[m][:, :, 0],
                          "material": material[m].astype(np.float32)} | {k: z[k][m] for k in ("score", "policy", "white")})
        self.a = {k: np.concatenate([p[k] for p in parts]) for k in parts[0]}

    def __len__(self):
        return len(self.a["score"])

    def values(self, model, idx) -> torch.Tensor:
        codes, _ = unpack(self.a["leaf"][idx].reshape(-1, 33))
        sign = torch.from_numpy(np.where(self.a["white"][idx], 1.0, -1.0).astype(np.float32))[:, None]
        v = model(*tensors((codes, self.a["features"][idx].reshape(len(codes), -1)))).view(len(idx), -1) * sign
        # A line that ends the game has nothing to add.
        v = v.clamp(-model.design["limit"], model.design["limit"])
        return torch.from_numpy(self.a["material"][idx]) + torch.where(torch.from_numpy(self.a["end"][idx]) == 0, v, 0.0)


def choice_losses(value: torch.Tensor, score: torch.Tensor, order: torch.Tensor | None = None,
                  scale: float | None = None) -> tuple[torch.Tensor, torch.Tensor]:
    """(score loss, expected loss of choosing by these values) for a batch of
    calculations. The second is what the player gives away, as expected score, when
    the choice is a softmax over the candidates' values: smooth, but close to the
    real thing. `order` is what the 2nd and 3rd candidate must beat the first by."""
    cfg = train_cfg()
    win = torch.sigmoid(score / cfg["wdl_scale"])
    score_loss = F.binary_cross_entropy_with_logits(value / cfg["wdl_scale"], win)
    if order is not None:
        value = value - torch.cat([torch.zeros(1), order])
    choice = torch.softmax(value / (scale or cfg["choice_scale"]), 1)
    return score_loss, ((win.amax(1, keepdim=True) - win) * choice).sum(1).mean()


@torch.no_grad()
def evaluate_trees(model, trees: Trees, batch: int = 16384) -> dict:
    """Held-out choices after looking at replies: expected score given away per 100
    choices, by the design's choice and by always playing the first candidate."""
    v = torch.cat([trees.values(model, np.arange(s, min(s + batch, len(trees)))) for s in range(0, len(trees), batch)]).numpy()
    score, p = trees.a["score"].astype(float), trees.a["policy"]
    order = model.order.round().int().tolist() if hasattr(model, "order") else [0, 0]
    win = 1 / (1 + np.exp(-score / train_cfg()["wdl_scale"]))
    lost, rows = 100 * (win.max(1, keepdims=True) - win), np.arange(len(win))
    out = {"intuition": (lost * p / p.sum(1, keepdims=True)).sum(1).mean(), "first": lost[:, 0].mean(),
           "chosen": lost[rows, v.argmax(1)].mean(),
           "chosen with order": lost[rows, (v - np.array([0, *order])).argmax(1)].mean(),
           "best share": (score.max(1) - score[rows, v.argmax(1)] <= 10).mean(),
           "first best share": (score.max(1) - score[:, 0] <= 10).mean()}
    return {k: round(float(x), 4) for k, x in out.items()} | {"order": "/".join(map(str, order))}


def tensors(x) -> tuple[torch.Tensor, torch.Tensor]:
    return torch.from_numpy(x[0]).long(), torch.from_numpy(x[1]).float()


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

    def forward(self, codes: torch.Tensor, _features=None) -> torch.Tensor:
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


class LinearModel(torch.nn.Module):
    """hce.linear.Linear in floating point, in centipawns, White's view. `design` is
    an entry of config/linear.toml."""

    def __init__(self, design: dict):
        super().__init__()
        self.design, h = design, len(HEADS[design["blend"]])
        self.split = design["squares"] == "rank and file"
        base = TaperedModel()
        for k in ("index", "sign", "phase"):
            self.register_buffer(k, getattr(base, k))
        piece = torch.tensor([100.0, 300, 300, 500, 900, 0]) * (design["learn"] != "deep")
        self.order = torch.nn.Parameter(torch.tensor([20.0, 60.0]))  # see hce.calc.Settings
        if self.split:
            self.piece = torch.nn.Parameter(piece.repeat(h, 1))
            self.rank = torch.nn.Parameter(torch.zeros(h, 6, 8))
            self.file = torch.nn.Parameter(torch.zeros(h, 6, 4))
        else:
            self.table = torch.nn.Parameter(piece.repeat_interleave(32).view(6, 32).repeat(h, 1, 1))
        self.extra = torch.nn.Parameter(torch.zeros(h, features.SIZE))
        mask = torch.zeros(features.SIZE)
        for g in design["groups"]:
            mask[features.SLICE[g]] = 1
        self.register_buffer("mask", mask)
        self.rounding = False

    def q(self, w):
        """Weights as a human would memorise them, once rounding is in the loop."""
        g = self.design["grain"]
        return w + (torch.round(w / g) * g - w).detach() if self.rounding else w

    def tables(self):
        if self.split:
            return self.q(self.piece)[:, :, None, None] + self.q(self.rank)[:, :, :, None] + self.q(self.file)[:, :, None, :]
        return self.q(self.table)

    def forward(self, codes, extra):
        squares = torch.arange(64)
        i, s = self.index[codes, squares], self.sign[codes, squares]
        phase = self.phase[codes].sum(1).clamp(max=MAX_PHASE)
        h = len(HEADS[self.design["blend"]])
        t = torch.cat([self.tables().reshape(h, 192), torch.zeros(h, 1)], 1)
        v = [(t[j][i] * s).sum(1) + extra @ (self.q(self.extra[j]) * self.mask) for j in range(h)]
        if self.design["blend"] == "taper":
            return v[0] * phase / MAX_PHASE + v[1] * (1 - phase / MAX_PHASE)
        return torch.where(phase >= STAGES[0], v[0], torch.where(phase >= STAGES[1], v[1], v[2]))

    def penalty(self):
        t = self.tables().reshape(-1, 6, 8, 4)
        pieces, pawns = t[:, 1:], t[:, 0, 1:7]
        return (pieces.diff(dim=2) ** 2).sum() + (pieces.diff(dim=3) ** 2).sum() \
            + (pawns.diff(dim=1) ** 2).sum() + (pawns.diff(dim=2) ** 2).sum() + (self.extra ** 2).sum()

    def settle(self):
        """Move what rank, file and piece values share into the piece value, so the
        memorised numbers are small: each piece's rank and file values centre on 0."""
        if not self.split:
            return
        with torch.no_grad():
            for part, rows in ((self.rank, slice(None)), (self.file, slice(None))):
                for t in range(5):
                    r = slice(1, 7) if t == 0 and part is self.rank else rows
                    mean = part[:, t, r].mean(1, keepdim=True)
                    part[:, t, r] -= mean
                    self.piece[:, t] += mean[:, 0]
            self.rank[:, 0, 0] = self.rank[:, 0, 7] = 0

    def to_evaluator(self, name: str) -> Linear:
        g = self.design["grain"]

        def ints(w):
            return torch.round(w.detach() / g).int().tolist()
        heads = []
        for j in range(len(HEADS[self.design["blend"]])):
            if self.split:
                sq = {"piece": ints(self.piece[j]), "rank": ints(self.rank[j]), "file": ints(self.file[j])}
            else:
                t = ints(self.table[j])
                t[0][:4] = t[0][28:] = [0] * 4
                sq = {"table": t}
            w = ints(self.extra[j])
            heads.append({"squares": sq, "features": {k: w[features.SLICE[k]] for k in self.design["groups"]}})
        return Linear({"kind": "linear", "name": name, **self.design, "heads": heads,
                       "order": [int(5 * torch.round(x / 5)) for x in self.order.detach()]})


MODELS = {"tapered": TaperedModel}


def designs() -> dict:
    """The linear designs of config/linear.toml: each entry changes the base design."""
    cfg = tomllib.loads((ROOT / "config/linear.toml").read_text())
    return {name: cfg["base"] | change for name, change in cfg["designs"].items()}


def losses(model, li, fi=None) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
    """(score loss, ranking loss, fishtest score loss) for one batch of each."""
    scale = train_cfg()["wdl_scale"]
    x, *rest = li
    sign, score, valid = (torch.from_numpy(np.asarray(r)) for r in rest)
    v = (model(*tensors(x)) * sign).view(score.shape) / scale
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
        x, *rest = fi
        sign, score = (torch.from_numpy(r) for r in rest)
        fish = F.binary_cross_entropy_with_logits(model(*tensors(x)) * sign / scale, torch.sigmoid(score / scale))
    return score_loss, rank, fish


@torch.no_grad()
def evaluate(model, lichess: Lichess, fishtest: Fishtest | None, batch: int = 32768) -> dict:
    """Held-out losses and candidate-ranking accuracy.

    `picks_best`: the evaluator's favourite among the candidates is within 10
    centipawns of the best of them, judged on the position right after each
    candidate. `intuition_best` is the same for the likeliest move. `critical`
    restricts both to positions where intuition loses 50 centipawns or more, and
    `unsure` to those where the player would calculate (the own-sense trigger).
    `rank_correlation` is Kendall's, over each position's pairs of candidates.
    """
    tot, n = np.zeros(3), 0
    ev_ok, in_ok, crit, ratings, unsure, agree = [], [], [], [], [], []
    for s in range(0, len(lichess), batch):
        idx = np.arange(s, min(s + batch, len(lichess)))
        li = lichess.batch(idx)
        fi = fishtest.batch(np.arange(s % max(1, len(fishtest)), min(len(fishtest), s % len(fishtest) + batch))) if fishtest else None
        tot += np.array([float(x) for x in losses(model, li, fi)]) * len(idx)
        n += len(idx)
        x, sign, score, valid = li
        v = (model(*tensors(x)).numpy() * sign).reshape(score.shape)
        v = np.where(valid, v, -np.inf)
        sc = np.where(valid, score.astype(np.int32), -10**6)
        best, rows = sc.max(1), np.arange(len(sc))
        ev_ok.append(best - sc[rows, v.argmax(1)] <= 10)
        in_ok.append(best - sc[:, 0] <= 10)
        crit.append(best - sc[:, 0] >= 50)
        ratings.append(lichess.a["rating"][idx])
        unsure.append(lichess.a["policy"][idx, 0] < UNSURE)
        for a in range(score.shape[1]):
            for b in range(a + 1, score.shape[1]):
                both = valid[:, a] & valid[:, b] & (score[:, a] != score[:, b])
                agree.append(np.sign(v[both, a] - v[both, b]) * np.sign(sc[both, a] - sc[both, b]))
    ev_ok, in_ok, crit, ratings, unsure = map(np.concatenate, (ev_ok, in_ok, crit, ratings, unsure))
    out = {"score_loss": tot[0] / n, "rank_loss": tot[1] / n, "fishtest_loss": tot[2] / n, "positions": n,
           "picks_best": ev_ok.mean(), "intuition_best": in_ok.mean(),
           "critical_share": crit.mean(), "critical_picks_best": ev_ok[crit].mean(),
           "unsure_share": unsure.mean(), "unsure_picks_best": ev_ok[unsure].mean(),
           "unsure_intuition_best": in_ok[unsure].mean(), "rank_correlation": np.concatenate(agree).mean()}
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


def nominal_leaf(ev: Linear, lichess: Lichess, n: int = 300) -> dict:
    """Average primitives to score a leaf, over held-out candidates each followed by
    a random reply: what the time strategy plans with."""
    rng, total, count = np.random.default_rng(0), Counter(), 0
    for i in range(n):
        codes, white = unpack(lichess.a["after"][i, :1])
        board = chess.Board.empty()
        for sq, c in enumerate(codes[0].tolist()):
            if c:
                board.set_piece_at(sq, chess.Piece((c - 1) % 6 + 1, c <= 6))
        board.turn = bool(white[0])
        state = ev.start(board)
        for _ in range(2):
            moves = list(board.legal_moves)
            if not moves:
                break
            m = moves[rng.integers(len(moves))]
            state = ev.advance(state, board, m)
            board.push(m)
        total += ev.leaf_ops(state)
        count += 1
    return {k: round(v / count, 2) for k, v in total.items()}


class Games:
    """Positions with game results only (hce.results_data), for Texel-style tuning."""

    def __init__(self, held_out: bool):
        z = np.load(RESULTS_FILE)
        m = z["split"] == held_out
        self.root, self.result = z["root"][m], z["result"][m]
        self.features = feature_rows(RESULTS_FILE, z["root"], "root")[m]

    def __len__(self):
        return len(self.result)

    def loss(self, model, idx):
        codes, _ = unpack(self.root[idx])
        v = model(*tensors((codes, self.features[idx])))
        return F.binary_cross_entropy_with_logits(v / train_cfg()["wdl_scale"], torch.from_numpy(self.result[idx]))


def train_linear(design: dict, name: str, folder: Path, fraction: float = 1.0, log=print, data=None):
    """Fit a design, then keep fitting with the rounded weights in the loop. The
    design's `learn` says from what:

        calculation   whole 3 x 3 calculations: the choice they lead to, and the
                      candidates' scores (hce.data.pack_tree)
        positions     the position after each candidate, scored and ranked
        results       game results alone, Texel-style
        deep          the same choice, but the design only adds to material counted at
                      the end of deeper lines, once per candidate

    The first two also use Stockfish's scores of fishtest positions."""
    cfg, how = train_cfg(), design["learn"]
    torch.manual_seed(cfg["seed"])
    rng = np.random.default_rng(cfg["seed"])
    model = LinearModel(design)
    d, t0 = data or Data(folder, fraction), time.time()
    main = {"calculation": d.trees, "positions": d.lichess, "results": d.games, "deep": d.deep}[how]
    n = {"calculation": cfg["batch"] // 4, "positions": cfg["batch"] // 4, "results": cfg["batch"], "deep": cfg["batch"] // 4}[how]
    steps, fi = len(main) // n, None if how in ("results", "deep") else d.fishtest
    held_out = d.val_deep if how == "deep" else d.val_trees

    def step(idx, f):
        if how == "results":
            return main.loss(model, idx)
        if how == "positions":
            score, rank, fish = losses(model, main.batch(idx), fi.batch(f))
            return cfg["score_weight"] * score + cfg["rank_weight"] * rank + cfg["fishtest_weight"] * fish
        if how == "deep":
            return cfg["choice_weight"] * choice_losses(main.values(model, idx), torch.from_numpy(main.a["score"][idx]).float(),
                                                         model.order, cfg["deep_scale"])[1]
        score, choice = choice_losses(main.values(model, idx), torch.from_numpy(main.a["score"][idx]).float(), model.order)
        x, sign, target = fi.batch(f)
        v = model(*tensors(x)) * torch.from_numpy(sign) / cfg["wdl_scale"]
        fish = F.binary_cross_entropy_with_logits(v, torch.sigmoid(torch.from_numpy(target) / cfg["wdl_scale"]))
        return cfg["score_weight"] * score + cfg["choice_weight"] * choice + cfg["fishtest_weight"] * fish

    for part, epochs, lr in (("float", cfg["epochs"], cfg["learning_rate"]),
                             ("rounded", cfg["rounded_epochs"], max(cfg["learning_rate"] / 8, design["grain"] / 8))):
        if part == "rounded":
            model.settle()
            floating = evaluate_trees(model, held_out)
            log(f"{name}: floating point, {time.time() - t0:.0f} s: {floating}")
            floats = {k: v.detach().clone() for k, v in model.state_dict().items()}
            model.rounding = True
        opt = torch.optim.Adam(model.parameters(), lr=lr)
        sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, steps * epochs)
        for _ in range(epochs):
            order, forder = rng.permutation(len(main)), None if fi is None else rng.permutation(len(fi))
            for s in range(steps):
                f = None if fi is None else forder[(s * cfg["batch"]) % len(forder):][:cfg["batch"]]
                loss = step(order[s * n:(s + 1) * n], f) + cfg["smoothness"] * model.penalty()
                opt.zero_grad()
                loss.backward()
                opt.step()
                sched.step()
    choices = evaluate_trees(model, held_out)
    log(f"{name}: whole numbers, {time.time() - t0:.0f} s: {choices}")
    ev = model.to_evaluator(name)
    ev.spec["nominal_leaf"] = nominal_leaf(ev, d.val_lichess)
    report = {"float": floating, "integer": choices, "positions": evaluate(model, d.val_lichess, d.val_fishtest),
              "trained_on": len(main), "seconds": round(time.time() - t0)}
    return ev, report, floats


class Data:
    """The datasets, each loaded when first needed."""

    def __init__(self, folder: Path, fraction: float = 1.0):
        self.folder, self.calcs, self.fraction = folder, folder.parent / "phase2", fraction

    lichess = cached_property(lambda self: Lichess(self.folder, "train", self.fraction))
    fishtest = cached_property(lambda self: Fishtest(self.folder, "train", self.fraction))
    trees = cached_property(lambda self: Trees(self.calcs, "train", self.fraction))
    games = cached_property(lambda self: Games(False))
    val_lichess = cached_property(lambda self: Lichess(self.folder, "val"))
    val_fishtest = cached_property(lambda self: Fishtest(self.folder, "val"))
    deep = cached_property(lambda self: Deep(self.calcs, "train", self.fraction))
    val_deep = cached_property(lambda self: Deep(self.calcs, "val"))
    val_trees = cached_property(lambda self: Trees(self.calcs, "val"))


def save(ev, out: Path, folder: Path, report: dict) -> None:
    manifest = folder / "manifest.json"
    files = train_cfg() | ({"designs": designs()} if ev.export()["kind"] == "linear" else {})
    prov = {"commit": git_commit(), "config_hash": stable_hash(files), "seed": train_cfg()["seed"],
            "data_hash": json.loads(manifest.read_text())["data_hash"] if manifest.exists() else None}
    out.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_text(out, json.dumps(ev.export() | {"report": report, "provenance": prov}) + "\n")
    print(f"wrote {out}", flush=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("kind", choices=sorted(MODELS) + ["linear"])
    ap.add_argument("out", type=Path, nargs="+")
    ap.add_argument("--data", type=Path, default=ROOT / "data" / "phase1")
    ap.add_argument("--fraction", type=float, default=1.0)
    a = ap.parse_args()
    if a.kind == "linear":
        data = Data(a.data, a.fraction)
        for out in a.out:
            ev, report, _ = train_linear(designs()[out.stem], out.stem, a.data, data=data)
            save(ev, out, a.data, report)
    else:
        ev, report = train(a.kind, a.data, a.out[0].stem, a.fraction)
        save(ev, a.out[0], a.data, report)


if __name__ == "__main__":
    main()
