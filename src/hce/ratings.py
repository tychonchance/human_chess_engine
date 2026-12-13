"""Ratings from raw PGNs, anchored to Stockfish's UCI_Elo levels.

Every Stockfish anchor `sf<elo>` is fixed at its measured rating from
config/anchors.toml (ADR 0003): the gaps come from our own matches, and sf2900 is
held at 2900. Margins leave out the scale's own uncertainty. Other players' ratings
are the maximum-likelihood fit of the logistic Elo model, with a draw counted as
half a point. The 95% margin uses a sandwich (robust) variance clustered by game
pair: both games of a colour-reversed pair share an opening, so they are not
independent, and the empirical spread of pair scores also reflects the draw rate.

Ordo (pinned in config/engines.toml) is kept as a cross-check of the point
estimates; its error simulation hangs on small samples, so it is not used for
margins.
"""

from __future__ import annotations

import csv
import math
import re
import subprocess
import tempfile
import tomllib
from functools import cache
from pathlib import Path

import numpy as np

from .config import ROOT, path

ANCHOR = re.compile(r"^sf(\d+)$")
K = math.log(10) / 400


@cache
def anchor_table() -> tuple[list[int], list[float]]:
    rows = tomllib.loads((ROOT / "config/anchors.toml").read_text())["rating"]
    labels = sorted(int(k) for k in rows)
    return labels, [float(rows[str(a)]) for a in labels]


def anchor_rating(label: int) -> float:
    """The measured rating of an anchor; between measured anchors, interpolated."""
    return float(np.interp(label, *anchor_table()))


def label_ratings(pgns: list[Path]) -> dict[str, float]:
    """Anchors at their labels, as in Phase 0's published tables."""
    names = {n for g in read_games(pgns) for n in g[:2]}
    return {n: float(m[1]) for n in names if (m := ANCHOR.match(n))}


def read_games(pgns: list[Path]) -> list[tuple[str, str, float, tuple[str, str]]]:
    """(white, black, white points, pair id) for each finished game.

    Time forfeits are dropped: no player's strength depends on the clock, so a
    forfeit only means an engine hung (see players.NO_CLOCK).
    """
    games = []
    for p in pgns:
        heads, head = [], None
        for line in p.read_text().splitlines():
            if line.startswith("[Event "):
                head = {}
                heads.append(head)
            if head is not None and line.startswith("[") and '"' in line:
                head[line[1:].split(" ", 1)[0]] = line.split('"')[1]
        for h in heads:
            pts = {"1-0": 1.0, "0-1": 0.0, "1/2-1/2": 0.5}.get(h.get("Result"))
            if pts is not None and h.get("Termination") != "time forfeit":
                games.append((h["White"], h["Black"], pts, (str(p), h.get("Round", ""))))
    return games


def score_table(pgns: list[Path]) -> dict[tuple[str, str], list[float]]:
    """(white, black) -> [white points, games]."""
    table: dict[tuple[str, str], list[float]] = {}
    for w, b, pts, _ in read_games(pgns):
        t = table.setdefault((w, b), [0.0, 0])
        t[0] += pts
        t[1] += 1
    return table


def fit(pgns: list[Path], anchors: dict[str, float] | None = None, iters: int = 100) -> dict[str, dict]:
    """Maximum-likelihood ratings with clustered 95% margins.

    Anchors default to every `sf<elo>` player at its measured rating. Players with
    all wins or all losses are clamped at 800 points beyond their opponents.
    """
    games = read_games(pgns)
    names = sorted({g[0] for g in games} | {g[1] for g in games})
    if anchors is None:
        anchors = {n: anchor_rating(int(m[1])) for n in names if (m := ANCHOR.match(n))}
    if not anchors:
        raise ValueError("no anchors among players")
    free = [n for n in names if n not in anchors]
    idx = {n: i for i, n in enumerate(free)}
    r = {n: anchors.get(n, float(np.mean(list(anchors.values())))) for n in names}

    w = np.array([idx.get(g[0], -1) for g in games])
    b = np.array([idx.get(g[1], -1) for g in games])
    s = np.array([g[2] for g in games])
    pair_ids = {pid: i for i, pid in enumerate(sorted({g[3] for g in games}))}
    pair = np.array([pair_ids[g[3]] for g in games])
    n = len(free)

    def ratings_vec():
        return np.array([r[g[0]] for g in games]), np.array([r[g[1]] for g in games])

    for _ in range(iters):  # Newton-Raphson on the free ratings
        rw, rb = ratings_vec()
        e = 1 / (1 + np.exp(-K * (rw - rb)))
        grad = np.zeros(n)
        hess = np.zeros((n, n))
        for side, sign in ((w, 1), (b, -1)):
            m = side >= 0
            np.add.at(grad, side[m], sign * K * (s[m] - e[m]))
        v = K * K * e * (1 - e)
        for i, j in ((w, w), (b, b)):
            m = (i >= 0) & (j >= 0)
            np.add.at(hess, (i[m], j[m]), -v[m])
        m = (w >= 0) & (b >= 0)
        np.add.at(hess, (w[m], b[m]), v[m])
        np.add.at(hess, (b[m], w[m]), v[m])
        hess -= 1e-9 * np.eye(n)
        step = np.linalg.solve(hess, -grad)
        step = np.clip(step, -200, 200)
        for name, i in idx.items():
            r[name] += step[i]
        if np.max(np.abs(step)) < 1e-4:
            break

    # Clamp players with perfect or zero scores, whose MLE diverges.
    for name in free:
        pts = sum(g[2] if g[0] == name else 1 - g[2] for g in games if name in g[:2])
        cnt = sum(1 for g in games if name in g[:2])
        opp = [r[g[1]] if g[0] == name else r[g[0]] for g in games if name in g[:2]]
        if pts in (0, cnt):
            r[name] = float(np.mean(opp)) + (800 if pts == cnt else -800)

    # Sandwich variance, clustered by pair.
    rw, rb = ratings_vec()
    e = 1 / (1 + np.exp(-K * (rw - rb)))
    scores = np.zeros((len(pair_ids), n))
    for side, sign in ((w, 1), (b, -1)):
        m = side >= 0
        np.add.at(scores, (pair[m], side[m]), sign * K * (s[m] - e[m]))
    meat = scores.T @ scores
    v = K * K * e * (1 - e)
    info = np.zeros((n, n))
    for i, j in ((w, w), (b, b)):
        m = (i >= 0) & (j >= 0)
        np.add.at(info, (i[m], j[m]), v[m])
    m = (w >= 0) & (b >= 0)
    np.add.at(info, (w[m], b[m]), -v[m])
    np.add.at(info, (b[m], w[m]), -v[m])
    try:
        inv = np.linalg.inv(info)
        cov = inv @ meat @ inv
    except np.linalg.LinAlgError:
        cov = np.full((n, n), np.inf)

    out = {}
    for name in names:
        played = [g for g in games if name in g[:2]]
        pts = sum(g[2] if g[0] == name else 1 - g[2] for g in played)
        se = 0.0 if name in anchors else float(math.sqrt(max(cov[idx[name], idx[name]], 0)))
        if name in idx and pts in (0, len(played)):
            se = math.inf
        out[name] = {"player": name, "rating": float(r[name]), "error95": 1.96 * se,
                     "games": len(played), "score": pts / len(played) if played else float("nan"),
                     "anchor": name in anchors}
    return out


def ordo_points(pgns: list[Path]) -> dict[str, float]:
    """Ordo's point estimates (no simulation), for cross-checking `fit`."""
    games = read_games(pgns)
    names = {g[0] for g in games} | {g[1] for g in games}
    anchors = {n: anchor_rating(int(m[1])) for n in names if (m := ANCHOR.match(n))}
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        combined = tmp / "all.pgn"
        combined.write_text("\n\n".join(p.read_text().rstrip() for p in pgns) + "\n")
        if len(anchors) == 1:
            (name, rating), = anchors.items()
            anchor_args = ["-a", str(rating), "-A", name]
        else:
            (tmp / "anchors.csv").write_text("".join(f'"{n}",{r}\n' for n, r in anchors.items()))
            anchor_args = ["-m", str(tmp / "anchors.csv")]
        out = tmp / "ratings.csv"
        subprocess.run([str(path("ordo")), "-p", str(combined), *anchor_args, "-w", "0",
                        "-c", str(out)], check=True, capture_output=True, text=True, timeout=120)
        with out.open() as f:
            return {row["PLAYER"].strip().strip('"'): float(row["RATING"])
                    for row in (dict((k.strip().strip('"'), v) for k, v in r.items())
                                for r in csv.DictReader(f, skipinitialspace=True))}
