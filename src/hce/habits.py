"""How strong players already spend their time, from published games with clock times.

    python -I -m hce.habits extract   # data/broadcast/raw/*.pgn.zst to data/broadcast/moves.npz, 1 to 2 minutes
    python -I -m hce.habits label 7   # Stockfish's lead of the best move in 15,000 of the positions; resumable
    python -I -m hce.habits odds      # what Maia-3 at each player's rating would play there; about 3 minutes
    python -I -m hce.habits           # where the time goes, by rating (docs/time-habits-plan.md)

The source is Lichess's monthly file of over-the-board broadcasts (CC BY-SA 4.0). Kept:
standard games from the normal starting position that began with at least an hour on the clock,
where both ratings are known, every move has a clock time, and the increment in the header
agrees with the clocks. Players become numbers, and no names are stored.

Time spent on a move is the fall in the player's clock plus the increment. It is missing
(-1) on a player's first move and where time is added at a time control.
"""

from __future__ import annotations

import io
import json
import re
import sys
from multiprocessing import Pool

import chess
import chess.pgn
import numpy as np
import zstandard

from .config import ROOT
from .data import _save

DIR = ROOT / "data/broadcast"
FILE, GROUPS = DIR / "moves.npz", ((0, 2000), (2000, 2200), (2200, 2400), (2400, 2550), (2550, 2650), (2650, 4000))
BANDS = (*GROUPS[:4], (2550, 4000))
LABELS, ODDS, EACH = DIR / "leads.jsonl", DIR / "odds.jsonl", 3000
MEN, COSTLY, FINE = DIR / "men.npz", 0.10, 0.02
HOUR, BONUS, SLACK = 3600, 240, 5  # seconds
CLOCK = re.compile(r"\[%clk (\d+):(\d+):(\d+)")
EVAL = re.compile(r"\[%eval (#?)(-?[\d.]+)")
NO_EVAL = -32768


def increment(control: str) -> int | None:
    """Seconds added per move, from the many ways that headers write it."""
    c = control.lower()
    m = re.search(r"\+\s*(\d+)\s*$", c) or re.search(r"(\d+)\s*(?:seconds?|secs?|seg|s\b|''|\")", c)
    return int(m[1]) if m else None


def games(file):
    """The text of each game with its headers."""
    with open(file, "rb") as f:
        lines, moves = [], False
        for line in io.TextIOWrapper(zstandard.ZstdDecompressor().stream_reader(f), "utf-8", errors="replace"):
            if line.startswith("[") and moves:
                yield "".join(lines)
                lines, moves = [], False
            moves |= line.startswith("1. ")
            lines.append(line)
        if moves:
            yield "".join(lines)


def header(text: str, name: str) -> str:
    m = re.search(rf'^\[{name} "(.*)"\]$', text, re.M)
    return m[1] if m else ""


def reason(text: str) -> str:
    """Why a game is left out, judged from its text alone, or nothing."""
    if header(text, "Variant") != "Standard" or header(text, "FEN"):
        return "not standard chess from the start"
    if not (header(text, "WhiteElo").isdigit() and header(text, "BlackElo").isdigit()):
        return "a rating is missing"
    clocks = [int(h) * 3600 + int(m) * 60 + int(s) for h, m, s in CLOCK.findall(text)]
    if len(clocks) < 40:
        return "fewer than 20 moves with clock times"
    if max(clocks[:4]) < HOUR - 60:
        return "under an hour a player"
    if increment(header(text, "TimeControl")) is None:
        return "no increment in the header"
    return ""


def moves(text: str):
    """One row per move, or why the game is left out."""
    game = chess.pgn.read_game(io.StringIO(text))
    inc, board = increment(header(text, "TimeControl")), game.board()
    elo = [int(header(text, "BlackElo")), int(header(text, "WhiteElo"))]
    who = [header(text, f"{c}FideId") or header(text, c) for c in ("Black", "White")]
    rows, last, before, took = [], [None, None], NO_EVAL, False
    for node in game.mainline():
        c = CLOCK.search(node.comment)
        if not c:
            return "a move has no clock time"
        now, us = int(c[1]) * 3600 + int(c[2]) * 60 + int(c[3]), board.turn
        spent = -1 if last[us] is None else last[us] - now + inc
        if spent < -BONUS:
            spent = -1
        elif last[us] is not None and spent < -SLACK:
            return "the clocks disagree with the increment"
        e = EVAL.search(node.comment)
        after = NO_EVAL if not e else (3000 if float(e[2]) > 0 or e[2] == "0" else -3000) if e[1] else round(max(-3000, min(3000, 100 * float(e[2]))))
        rows.append((board.fen(), node.move.uci(), board.ply(), us, elo[us], who[us], max(spent, -1 if last[us] is None or spent == -1 else 0),
                     now if last[us] is None else last[us], before, after, took))
        last[us], before, took = now, after, board.is_capture(node.move)
        board.push(node.move)
    return rows if not game.errors else "moves that can't be read"


def extract() -> None:
    from collections import Counter
    left, kept, players, cols = Counter(), 0, {}, []
    texts, total = [], 0
    for file in sorted((DIR / "raw").glob("*.pgn.zst")):
        for text in games(file):
            total += 1
            if why := reason(text):
                left[why] += 1
            else:
                texts.append(text)
    with Pool(4) as pool:
        for rows in pool.imap(moves, texts, 50):
            if isinstance(rows, str):
                left[rows] += 1
                continue
            cols += [(kept, *r[:5], players.setdefault(r[5], len(players)), *r[6:]) for r in rows]
            kept += 1
    names = ("game", "fen", "move", "ply", "white", "elo", "player", "spent", "clock", "before", "after", "took")
    types = (np.int32, "S92", "S5", np.int16, bool, np.int16, np.int32, np.int32, np.int32, np.int16, np.int16, bool)
    _save(FILE, **{n: np.array(c, t) for n, t, c in zip(names, types, zip(*cols))})
    print(f"{total} games, {kept} kept with {len(cols)} moves by {len(players)} players. Left out: "
          + ", ".join(f"{n} {why}" for why, n in left.most_common()))


def load() -> dict:
    """The moves, with `thought`: from the player's first think of a minute, so without most prepared moves."""
    z = np.load(FILE)
    d = {k: z[k] for k in z.files}
    side = d["game"].astype(int) * 2 + d["white"]
    long = np.flatnonzero(d["spent"] >= 60)
    first = np.full(side.max() + 1, 10_000)
    np.minimum.at(first, side[long], d["ply"][long])
    if not MEN.exists():
        _save(MEN, men=np.array([sum(c.isalpha() for c in f.decode().split(" ", 1)[0]) for f in d["fen"]], np.int8))
    return d | {"thought": d["ply"] >= first[side], "men": np.load(MEN)["men"].astype(int)}


def lost(d: dict) -> np.ndarray:
    """Expected score that each move gave away, by Lichess's evaluations, or nan where one is missing."""
    from .critical import win
    sign, known = np.where(d["white"], 1.0, -1.0), (d["before"] != NO_EVAL) & (d["after"] != NO_EVAL)
    return np.where(known, np.maximum(win(sign * d["before"]) - win(sign * d["after"]), 0), np.nan)


def pace(d: dict) -> np.ndarray:
    """How long a player thought, against what is usual with that much time left at that stage: from 0
    (the fastest) to 1 (the slowest), and nan for opening moves and unknown times."""
    out, k = np.full(len(d["spent"]), np.nan), np.flatnonzero(d["thought"] & (d["spent"] >= 0))
    left, men, move = np.log(d["clock"][k] + 30.0), d["men"][k], d["ply"][k] // 2 + 1
    x = np.column_stack([np.ones(len(k)), left, left ** 2, men, men ** 2, np.clip(41 - move, 0, 30), move > 40, d["elo"][k]]).astype(float)
    y = np.log(d["spent"][k] + 5.0)
    rest = y - x @ np.linalg.lstsq(x, y, rcond=None)[0]
    out[k] = np.argsort(np.argsort(rest, kind="stable"), kind="stable") / (len(k) - 1)
    return out


def senses(d: dict, bad: np.ndarray, fine: np.ndarray, speed: np.ndarray, least: int = 5) -> tuple[float, float, int]:
    """Danger sense: how much slower than on their `fine` moves players are on their `bad` ones, in pace.
    The mean over players with at least `least` bad moves, how much players really differ (one standard
    deviation of their figures, beyond chance), and how many players."""
    size = d["player"].max() + 1

    def each(at):
        n = np.maximum(np.bincount(d["player"][at], minlength=size), 1)
        m = np.bincount(d["player"][at], speed[at], size) / n
        return n, m, (np.bincount(d["player"][at], speed[at] ** 2, size) / n - m ** 2) / np.maximum(n - 1, 1)

    (n, m, v), (n2, m2, v2) = each(bad), each(fine)
    k = (n >= least) & (n2 >= 20)
    gap = (m - m2)[k]
    return float(gap.mean()), float(max(gap.var(ddof=1) - (v + v2)[k].mean(), 0) ** 0.5), int(k.sum())


def main() -> None:
    d = load()
    speed, loss, known = pace(d), lost(d), d["thought"] & (d["spent"] >= 0)
    men, move, costly = d["men"], d["ply"] // 2 + 1, loss >= COSTLY
    print("rating | players | moves | seconds a move | 24+ men | 12 to 23 | under 12 | moves 31 to 40 | costly mistakes in 40 moves | "
          "of them played faster than usual | of them in under a minute | danger sense, and its spread between players")
    for lo, hi in GROUPS:
        k = known & (d["elo"] >= lo) & (d["elo"] < hi)
        t = [d["spent"][k & c].mean() for c in (men >= 24, (men >= 12) & (men < 24), men < 12, (move > 30) & (move <= 40))]
        bad = k & costly
        middle, spread, n = senses(d, np.flatnonzero(bad), np.flatnonzero(k & (loss < FINE)), speed)
        print(f"{lo}-{hi} | {len(set(d['player'][k]))} | {k.sum()} | {d['spent'][k].mean():.0f} | " + " | ".join(f"{s:.0f}" for s in t)
              + f" | {40 * costly[k & ~np.isnan(loss)].mean():.1f} | {(speed[bad] < 0.5).mean():.0%} | {(d['spent'][bad] < 60).mean():.0%} | "
              f"{middle:.2f} ± {spread:.2f} ({n} players)")
    middle, spread, n = senses(d, np.flatnonzero(known & costly), np.flatnonzero(known & (loss < FINE)), speed)
    print(f"\nAll players: danger sense {middle:.3f}, real spread {spread:.3f} ({n} players)")


def sample(d: dict) -> np.ndarray:
    """EACH moves per rating group, in random order: those with a known time and a real choice of moves."""
    rng, ok = np.random.default_rng(0), np.flatnonzero(d["thought"] & (d["spent"] >= 0))
    picks = [rng.choice(k, EACH, replace=False) for lo, hi in BANDS if len(k := ok[(d["elo"][ok] >= lo) & (d["elo"][ok] < hi)])]
    return rng.permutation(np.concatenate(picks))


def look(rows: list[tuple[int, str]]) -> list[dict]:
    from .critical import leads
    return [{"row": i, "sf": s} for (i, _), s in zip(rows, leads([chess.Board(f) for _, f in rows]))]


def label(which: np.ndarray, d: dict, file, workers: int = 3) -> None:
    """Stockfish's best and second-best move in the given rows. Appends, so it can stop and resume."""
    done = {json.loads(line)["row"] for line in open(file)} if file.exists() else set()
    todo = [(int(i), d["fen"][i].decode()) for i in which if int(i) not in done]
    with Pool(workers) as pool, open(file, "a") as out:
        for part in pool.imap_unordered(look, [todo[i:i + 40] for i in range(0, len(todo), 40)]):
            out.write("".join(json.dumps(r) + "\n" for r in part))
            out.flush()


def odds(d: dict) -> None:
    """Maia-3's likeliest moves in every sampled position, in the order of `sample`. Its ratings stop helping at 2600."""
    from .response import ask_maia
    ask_maia([(d["fen"][i].decode(), int(np.clip(d["elo"][i], 1100, 2600))) for i in sample(d)], ODDS.with_suffix(".in"), ODDS)


if __name__ == "__main__":
    if not sys.argv[1:]:
        main()
    elif sys.argv[1:] == ["extract"]:
        extract()
    elif sys.argv[1] == "label":
        data = load()
        label(sample(data), data, LABELS, *map(int, sys.argv[2:]))
    elif sys.argv[1:] == ["odds"]:
        odds(load())
