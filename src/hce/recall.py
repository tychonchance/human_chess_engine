"""Candidate recall: how often the intuition model's top-k holds a good move.

    python -m hce.recall extract   # stream a Lichess month, sample positions per rating
    python -m hce.recall label     # Maia-3 candidates + Stockfish scores (resumable)
    python -m hce.recall report    # recall tables from the labelled rows

Positions come from rated blitz and rapid games in which both players are near
the target rating, one position per game at a random ply after the first ten,
deduplicated by position. Nothing but the sampled positions is stored: the
monthly file is streamed and never written to disk.
"""

from __future__ import annotations

import io
import json
import random
import sys
from concurrent.futures import ProcessPoolExecutor

import chess
import chess.engine
import chess.pgn
import numpy as np

from .config import ROOT, path, stable_hash
from .hybrid import MaiaClient, forcing_moves
from .io import atomic_write_text, read_jsonl

MONTH = "2026-10"
URL = f"https://database.lichess.org/standard/lichess_db_standard_rated_{MONTH}.pgn.zst"
DATA = ROOT / "data" / "recall"
TARGETS = {1500: 50, 2200: 50, 2600: 100}   # rating: max distance of each player
PER_RATING = 12_000
NODES = 500_000
SEED = 20261206
KS = (1, 2, 3, 5)


def _games(stream):
    """Yield (headers dict, movetext) from a PGN text stream."""
    headers, moves = {}, []
    for line in stream:
        if line.startswith("["):
            if moves:
                yield headers, " ".join(moves)
                headers, moves = {}, []
            key, _, val = line[1:].partition(" ")
            headers[key] = val.strip().rstrip("]").strip('"')
        elif line.strip():
            moves.append(line.strip())
    if moves:
        yield headers, " ".join(moves)


def extract() -> None:
    import urllib.request
    import zstandard

    DATA.mkdir(parents=True, exist_ok=True)
    rng = random.Random(SEED)
    out = {r: [] for r in TARGETS}
    seen: set[str] = set()
    n = 0
    with urllib.request.urlopen(URL) as resp:
        text = io.TextIOWrapper(zstandard.ZstdDecompressor().stream_reader(resp), encoding="utf-8")
        for h, movetext in _games(text):
            n += 1
            if n % 500_000 == 0:
                print(f"{n} games read; " + ", ".join(f"{r}: {len(v)}" for r, v in out.items()), flush=True)
            if all(len(v) >= PER_RATING for v in out.values()):
                break
            event = h.get("Event", "")
            if not ("Blitz" in event or "Rapid" in event):
                continue
            try:
                we, be = int(h["WhiteElo"]), int(h["BlackElo"])
            except (KeyError, ValueError):
                continue
            target = next((r for r, d in TARGETS.items() if abs(we - r) <= d and abs(be - r) <= d), None)
            if target is None or len(out[target]) >= PER_RATING:
                continue
            game = chess.pgn.read_game(io.StringIO(movetext))
            moves = list(game.mainline_moves()) if game else []
            if len(moves) < 20:
                continue
            ply = rng.randrange(10, len(moves))
            board = chess.Board()
            for m in moves[:ply]:
                board.push(m)
            key = " ".join(board.fen().split()[:4])
            if key in seen:
                continue
            seen.add(key)
            out[target].append({"game": h.get("Site", ""), "white_elo": we, "black_elo": be,
                                "event": event, "ply": ply, "fen": board.fen(),
                                "history": [m.uci() for m in moves[:ply]], "played": moves[ply].uci()})
    for r, rows in out.items():
        atomic_write_text(DATA / f"positions_{r}.jsonl", "".join(json.dumps(row) + "\n" for row in rows))
        print(f"{r}: {len(rows)} positions")
    meta = {"url": URL, "games_read": n, "seed": SEED, "targets": TARGETS, "per_rating": PER_RATING}
    atomic_write_text(DATA / "extract_meta.json", json.dumps(meta, indent=1))


def _cp(score: chess.engine.PovScore, turn: bool) -> int:
    return score.pov(turn).score(mate_score=10_000)


def _label_shard(args) -> int:
    rating, rows, out_path = args
    maia = MaiaClient(rating, seed=SEED)
    sf = chess.engine.SimpleEngine.popen_uci(str(path("stockfish")))
    sf.configure({"Threads": 1, "Hash": 64})
    lim = chess.engine.Limit(nodes=NODES)
    with open(out_path, "a") as f:
        for row in rows:
            board = chess.Board(row["fen"])
            pos = "position startpos moves " + " ".join(row["history"])
            sampled, cands = maia.query(pos)
            top = [c.move for c in cands]
            best = sf.analyse(board, lim)
            forcing = [m.uci() for m in forcing_moves(board)]
            pool = list(dict.fromkeys(top + forcing + [row["played"], best["pv"][0].uci()]))
            infos = sf.analyse(board, lim, multipv=len(pool),
                               root_moves=[chess.Move.from_uci(m) for m in pool])
            scores = {i["pv"][0].uci(): _cp(i["score"], board.turn) for i in infos if i.get("pv")}
            f.write(json.dumps({"game": row["game"], "rating": rating, "ply": row["ply"],
                                "maia_top": top, "maia_policy": [c.policy for c in cands], "maia_sampled": sampled, "forcing": forcing,
                                "played": row["played"], "sf_best": best["pv"][0].uci(),
                                "sf_best_cp": _cp(best["score"], board.turn), "scores": scores}) + "\n")
            f.flush()
    maia.close()
    sf.quit()
    return len(rows)


def label(workers: int = 2) -> None:
    tasks = []
    for r in TARGETS:
        rows = [json.loads(l) for l in (DATA / f"positions_{r}.jsonl").open()][:10_000]
        for w in range(workers):
            out = DATA / f"labels_{r}_{w}.jsonl"
            done = {row["game"] for row in read_jsonl(out)}
            todo = [row for row in rows[w::workers] if row["game"] not in done]
            if todo:
                tasks.append((r, todo, out))
    with ProcessPoolExecutor(workers) as ex:
        for n in ex.map(_label_shard, tasks):
            print(f"labelled {n}", flush=True)


def report() -> dict:
    """Recall@k: share of positions whose top-k holds a move within 30 cp of the best."""
    result = {}
    for r in TARGETS:
        # One row per game, even if a crash made a shard repeat one.
        rows = list({x["game"]: x for f in sorted(DATA.glob(f"labels_{r}_*.jsonl")) for x in read_jsonl(f)}.values())
        if not rows:
            continue
        table = {}
        for variant in ("maia", "maia+forcing"):
            for k in KS:
                hit_best = hit_30 = 0
                loss = []
                for x in rows:
                    best = max(x["sf_best_cp"], max(x["scores"].values()))
                    cands = x["maia_top"][:k] + (x["forcing"] if variant == "maia+forcing" else [])
                    got = max(x["scores"].get(m, -10_000) for m in cands)
                    hit_best += x["sf_best"] in cands
                    hit_30 += best - got <= 30
                    loss.append(min(best - got, 1000))
                table[f"{variant} k={k}"] = {"best": hit_best / len(rows), "within30": hit_30 / len(rows),
                                             "mean_cp_loss": float(np.mean(loss))}
        played = sum(x["played"] == x["sf_best"] for x in rows) / len(rows)
        result[r] = {"positions": len(rows), "human_played_best": played, "table": table}
    data_hash = stable_hash(sorted(p.name + str(p.stat().st_size) for p in DATA.glob("positions_*.jsonl")))
    for r, v in result.items():
        print(f"\nRating {r}: {v['positions']} positions (data {data_hash}); "
              f"the human played Stockfish's best move {100 * v['human_played_best']:.1f}%")
        print(f"{'candidates':20} {'best':>6} {'≤30cp':>6} {'cp loss':>8}")
        for name, t in v["table"].items():
            print(f"{name:20} {100 * t['best']:6.1f} {100 * t['within30']:6.1f} {t['mean_cp_loss']:8.1f}")
    return result


if __name__ == "__main__":
    {"extract": extract, "label": label, "report": report}[sys.argv[1] if len(sys.argv) > 1 else "report"]()
