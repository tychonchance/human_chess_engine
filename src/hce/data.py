"""The datasets: Lichess positions with labelled candidates, and fishtest positions.

Stages, each writing complete files only and skipping what exists, so any of
them can be killed and re-run. Where they run is up to the caller: hce.cloud
fans them out on Modal.

    extract(month)      stream a Lichess month; sample positions near each rating
    collate()           deduplicate, split by game, write shards of positions
    (Maia-3)            candidates for each shard, by the AGPL batch program
    label(shard)        Stockfish scores of the top candidates, at fixed depth
    fishtest(file)      sample scored positions from one fishtest PGN
    finish()            pack everything into arrays and write the manifest

Splits are by game, from a hash of the game's id, and each position is kept once
across the whole dataset, so neither a game nor a position is in two splits.

Arrays: a position is 33 bytes: 64 four-bit codes (0 empty, 1-6 White's pawn to
king, 7-12 Black's) and the side to move (1 for White). Scores are centipawns for
the side that chose the move (Lichess) or the side to move (fishtest).
"""

from __future__ import annotations

import gzip
import hashlib
import io
import json
import random
import re
import tomllib
from datetime import date, timedelta
from functools import cache
from pathlib import Path

import chess
import chess.engine
import chess.pgn
import numpy as np

from .config import ROOT, path
from .io import atomic_write_text, read_jsonl

DATA = ROOT / "data"
MATE_CP = 10_000
HISTORY = 7   # moves before the position that the intuition model also sees
SPLITS = ("train", "val", "test")


@cache
def data_cfg() -> dict:
    return tomllib.loads((ROOT / "config/data.toml").read_text())


# --- shared ------------------------------------------------------------------

def split_of(game_id: str) -> str:
    n = int.from_bytes(hashlib.sha256(game_id.encode()).digest()[:8], "big") % 100
    s = data_cfg()["splits"]
    return "test" if n < s["test"] else "val" if n < s["test"] + s["val"] else "train"


def pack(board: chess.Board) -> bytes:
    codes = bytearray(64)
    for sq, p in board.piece_map().items():
        codes[sq] = p.piece_type + (0 if p.color else 6)
    return bytes(codes[i] | codes[i + 1] << 4 for i in range(0, 64, 2)) + bytes([board.turn])


def unpack(rows: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(codes [n, 64], White to move [n]) from packed rows [n, 33]."""
    b = rows[:, :32]
    codes = np.empty((len(rows), 64), np.uint8)
    codes[:, 0::2], codes[:, 1::2] = b & 15, b >> 4
    return codes, rows[:, 32].astype(bool)


def key(packed: bytes) -> int:
    """64-bit position hash. Castling and en passant rights are left out: the
    evaluators do not see them, so such positions count as the same."""
    return int.from_bytes(hashlib.blake2b(packed, digest_size=8).digest(), "little")


def _save(file: Path, **arrays) -> None:
    file.parent.mkdir(parents=True, exist_ok=True)
    tmp = file.with_name("." + file.name + ".tmp.npz")
    np.savez(tmp, **arrays)
    tmp.replace(file)


# --- Lichess -----------------------------------------------------------------

def pgn_games(stream):
    """Yield (headers, movetext) from a PGN text stream."""
    headers, moves = {}, []
    for line in stream:
        if line[0] == "[":
            if moves:
                yield headers, " ".join(moves)
                headers, moves = {}, []
            name, _, val = line[1:].partition(" ")
            headers[name] = val.strip().rstrip("]").strip('"')
        elif line.strip():
            moves.append(line.strip())
    if moves:
        yield headers, " ".join(moves)


NOISE = re.compile(r"\{[^}]*\}|\d+\.+|[?!]+|1-0|0-1|1/2-1/2|\*|\$\d+")


def sans(movetext: str) -> list[str]:
    return NOISE.sub(" ", movetext).split()


def extract(month: str, out: Path) -> dict:
    """Sample this month's share of each rating's positions into out/<month>.jsonl."""
    import urllib.request
    import zstandard

    cfg, file = data_cfg()["lichess"], out / f"{month}.jsonl"
    meta_file = out / f"{month}.meta.json"
    if meta_file.exists():
        return json.loads(meta_file.read_text())
    out.mkdir(parents=True, exist_ok=True)
    rng = random.Random(f"{data_cfg()['seed']} {month}")
    # A tenth more than needed, to cover duplicates.
    quota = {int(r): int(1.1 * c["positions"] / len(cfg["months"])) for r, c in cfg["ratings"].items()}
    want = {int(r): c for r, c in cfg["ratings"].items()}
    got = dict.fromkeys(want, 0)
    url = f"https://database.lichess.org/standard/lichess_db_standard_rated_{month}.pgn.zst"
    read = 0
    tmp = file.with_suffix(".part")
    with urllib.request.urlopen(url) as resp, tmp.open("w") as f:
        text = io.TextIOWrapper(zstandard.ZstdDecompressor().stream_reader(resp, read_size=1 << 20), encoding="utf-8")
        for h, movetext in pgn_games(text):
            read += 1
            if read % 2_000_000 == 0:
                print(f"{month}: {read / 1e6:.0f}M games, {got}", flush=True)
                if all(got[r] >= quota[r] for r in got):
                    break
            try:
                we, be = int(h["WhiteElo"]), int(h["BlackElo"])
            except (KeyError, ValueError):
                continue
            target = next((r for r, c in want.items()
                           if abs(we - r) <= c["window"] and abs(be - r) <= c["window"]), None)
            if target is None or got[target] >= quota[target]:
                continue
            if not ("Blitz" in h.get("Event", "") or "Rapid" in h.get("Event", "")):
                continue
            moves = sans(movetext)
            if len(moves) < 20:
                continue
            plies = set(rng.sample(range(10, len(moves)), min(want[target]["per_game"], len(moves) - 10)))
            board, fens, ucis = chess.Board(), [], []
            for ply, san in enumerate(moves[:max(plies) + 1]):
                fens.append(board.fen())
                m = board.parse_san(san)
                if ply in plies:
                    k = max(0, ply - HISTORY)
                    f.write(json.dumps({"game": h["Site"].rsplit("/", 1)[-1], "rating": target, "ply": ply,
                                        "fen": fens[k], "moves": ucis[k:], "played": m.uci()}) + "\n")
                    got[target] += 1
                ucis.append(m.uci())
                board.push(m)
    tmp.replace(file)
    meta = {"url": url, "games_read": read, "positions": got}
    atomic_write_text(meta_file, json.dumps(meta))
    return meta


def board_of(row: dict) -> chess.Board:
    b = chess.Board(row["fen"])
    for m in row["moves"]:
        b.push_uci(m)
    return b


def collate(src: Path, out: Path) -> int:
    """Deduplicate the months' positions and write shards; returns their number."""
    cfg = data_cfg()["lichess"]
    done = out / "shards.json"
    if done.exists():
        return json.loads(done.read_text())["shards"]
    out.mkdir(parents=True, exist_ok=True)
    seen, rows = set(), []
    left = {int(r): c["positions"] for r, c in cfg["ratings"].items()}
    dropped = 0
    for month in cfg["months"]:
        share = {r: n // (len(cfg["months"]) - cfg["months"].index(month)) for r, n in left.items()}
        for row in read_jsonl(src / f"{month}.jsonl"):
            if share[row["rating"]] <= 0:
                continue
            board = board_of(row)
            if board.legal_moves.count() < 2:
                continue
            k = key(pack(board))
            if k in seen:
                dropped += 1
                continue
            seen.add(k)
            share[row["rating"]] -= 1
            left[row["rating"]] -= 1
            rows.append(row | {"split": split_of(row["game"])})
    random.Random(data_cfg()["seed"]).shuffle(rows)
    size = cfg["shard_positions"]
    n = -(-len(rows) // size)
    for i in range(n):
        atomic_write_text(out / f"{i:04d}.positions.jsonl",
                          "".join(json.dumps(r) + "\n" for r in rows[i * size:(i + 1) * size]))
    atomic_write_text(done, json.dumps({"shards": n, "positions": len(rows), "duplicates_dropped": dropped,
                                        "short_of_target": left}))
    return n


def cp(score: chess.engine.PovScore, turn: bool) -> int:
    v = score.pov(turn).score(mate_score=MATE_CP)
    return max(-MATE_CP, min(MATE_CP, v))


def label(shard: int, folder: Path) -> int:
    """Score each position's top candidates; writes <shard>.labels.jsonl."""
    out = folder / f"{shard:04d}.labels.jsonl"
    if out.exists():
        return 0
    cfg = data_cfg()["label"]
    rows = read_jsonl(folder / f"{shard:04d}.positions.jsonl")
    cands = read_jsonl(folder / f"{shard:04d}.candidates.jsonl")
    if len(rows) != len(cands):
        raise RuntimeError(f"shard {shard}: {len(rows)} positions but {len(cands)} candidate rows")
    sf = chess.engine.SimpleEngine.popen_uci(str(path("stockfish")))
    sf.configure({"Threads": 1, "Hash": 32})
    lines = []
    for row, c in zip(rows, cands):
        board = board_of(row)
        pool = [chess.Move.from_uci(m) for m, _ in c["top"][:cfg["score"]]]
        # A new game each time clears the hash, so a label depends on nothing else.
        infos = sf.analyse(board, chess.engine.Limit(depth=cfg["depth"], nodes=cfg["max_nodes"]), multipv=len(pool),
                           root_moves=pool, game=object())
        scores = {i["pv"][0].uci(): cp(i["score"], board.turn) for i in infos if i.get("pv")}
        lines.append(json.dumps({"top": c["top"], "scores": [scores.get(m.uci()) for m in pool]}) + "\n")
    sf.quit()
    atomic_write_text(out, "".join(lines))
    return len(rows)


def pack_lichess(shard: int, folder: Path, out: Path) -> None:
    """One shard as arrays, a row per position: the root, the position after each
    scored candidate, scores (cp, the mover's view; missing = -32768), the
    intuition model's probabilities, rating, split and game."""
    file = out / f"lichess_{shard:04d}.npz"
    if file.exists():
        return
    rows = read_jsonl(folder / f"{shard:04d}.positions.jsonl")
    labels = read_jsonl(folder / f"{shard:04d}.labels.jsonl")
    k = data_cfg()["label"]["score"]
    n = len(rows)
    a = {"root": np.zeros((n, 33), np.uint8), "after": np.zeros((n, k, 33), np.uint8),
         "score": np.full((n, k), -32768, np.int16), "policy": np.zeros((n, k), np.float32),
         "rating": np.zeros(n, np.int16), "split": np.zeros(n, np.uint8), "game": np.zeros(n, np.uint64),
         "played": np.full(n, 255, np.uint8)}
    for i, (row, lab) in enumerate(zip(rows, labels, strict=True)):
        board = board_of(row)
        a["root"][i] = np.frombuffer(pack(board), np.uint8)
        a["rating"][i], a["split"][i] = row["rating"], SPLITS.index(row["split"])
        a["game"][i] = int.from_bytes(hashlib.blake2b(row["game"].encode(), digest_size=8).digest(), "little")
        for j, ((m, p), s) in enumerate(zip(lab["top"], lab["scores"])):
            if s is None:
                continue
            board.push_uci(m)
            a["after"][i, j] = np.frombuffer(pack(board), np.uint8)
            board.pop()
            a["score"][i, j], a["policy"][i, j] = s, p
            if m == row["played"]:
                a["played"][i] = j
    _save(file, **a)


# --- the positions a calculation scores (Phase 2) ------------------------------

UNSURE = 0.63   # the own-sense trigger's threshold at 1500 (Gate 0)
REPLIES = 3


def tree_rows(shard: int, folder: Path) -> list[dict]:
    """The shard's positions where the player would calculate and every candidate
    has a score: {fen, moves, rating, split, game, top, scores}."""
    k, out = data_cfg()["label"]["score"], []
    for row, lab in zip(read_jsonl(folder / f"{shard:04d}.positions.jsonl"),
                        read_jsonl(folder / f"{shard:04d}.labels.jsonl"), strict=True):
        if lab["top"][0][1] < UNSURE and len(lab["scores"]) == k and None not in lab["scores"]:
            out.append({x: row[x] for x in ("fen", "moves", "rating", "split", "game")}
                       | {"top": lab["top"][:k], "scores": lab["scores"]})
    return out


def tree_requests(rows: list[dict]) -> list[dict]:
    """One request for the intuition model's replies per candidate, in order."""
    return [{"fen": r["fen"], "moves": r["moves"] + [m], "elo": r["rating"]} for r in rows for m, _ in r["top"]]


def pack_tree(rows: list[dict], replies: list[dict], file: Path) -> None:
    """Arrays with a row per position: the quiet position at the end of each of the
    3 x 3 lines (after hce.captures.settle), `end` (0 a position to score, 1 mate
    for the mover, -1 mate against, 2 a draw, 3 no such reply), whether the player is White, and the candidates'
    scores and probabilities. Held-out rows are also written as text, with their
    moves, for hce.study."""
    from .captures import settle
    n, k = len(rows), data_cfg()["label"]["score"]
    a = {"leaf": np.zeros((n, k, REPLIES, 33), np.uint8), "end": np.full((n, k, REPLIES), 3, np.int8),
         "score": np.array([r["scores"] for r in rows], np.int16),
         "policy": np.array([[p for _, p in r["top"]] for r in rows], np.float32),
         "rating": np.array([r["rating"] for r in rows], np.int16),
         "split": np.array([SPLITS.index(r["split"]) for r in rows], np.uint8), "white": np.zeros(n, bool)}
    held = []
    for i, r in enumerate(rows):
        board = board_of(r)
        us, mine = board.turn, replies[i * k:(i + 1) * k]
        a["white"][i] = us  # the player to choose a move
        for j, (m, _) in enumerate(r["top"]):
            b = board.copy(stack=False)
            b.push_uci(m)
            if b.is_checkmate() or b.is_stalemate():
                a["end"][i, j, 0] = 1 if b.is_checkmate() else 2
                mine[j]["top"] = []
            for x, (reply, _) in enumerate(mine[j]["top"][:REPLIES]):
                c = b.copy(stack=False)
                c.push_uci(reply)
                for move, _ in settle(c):
                    if move:
                        c.push(move)
                if c.is_checkmate():
                    a["end"][i, j, x] = -1 if c.turn == us else 1
                elif c.is_stalemate() or c.is_insufficient_material():
                    a["end"][i, j, x] = 2
                else:
                    a["end"][i, j, x] = 0
                    a["leaf"][i, j, x] = np.frombuffer(pack(c), np.uint8)
        if r["split"] == "val":
            held.append(json.dumps({"fen": board.fen(), "rating": r["rating"], "top": r["top"], "scores": r["scores"],
                                    "replies": [q["top"][:5] for q in mine]}) + "\n")
    _save(file, **a)
    atomic_write_text(file.with_suffix(".val.jsonl"), "".join(held))


DEEP = (3, 3, 2)  # the pattern of the deep lines


def deep_lines(rows: list[dict], replies: list[dict]):
    """(row, its number among `rows`, candidate, reply) for every line of a 1500
    player that goes on after the opponent's reply."""
    k = data_cfg()["label"]["score"]
    for i, r in enumerate(rows):
        if r["rating"] != 1500:
            continue
        board = board_of(r)
        for j, (m, _) in enumerate(r["top"]):
            b = board.copy(stack=False)
            b.push_uci(m)
            if b.is_checkmate() or b.is_stalemate():
                continue
            for reply, _ in replies[i * k + j]["top"][:REPLIES]:
                c = b.copy(stack=False)
                c.push_uci(reply)
                if not (c.is_checkmate() or c.is_stalemate()):
                    yield r, i, j, reply


def pack_deep(rows: list[dict], replies: list[dict], answers: list[dict], file: Path) -> None:
    """`material`: each candidate's value from counting material at the end of the
    3 x 3 x 2 lines, captures settled, centipawns for the player; a row per row of
    the shard's calc file, with -32768 for other ratings. Held-out rows are also
    written as text with the player's answers, for hce.study."""
    from .calc import MaxCalculation, Settings
    from .cost import Ledger
    from .evaluators import make_evaluator
    k, ev = data_cfg()["label"]["score"], make_evaluator("material")
    material = np.full((len(rows), k), -32768, np.int16)
    after: dict[int, dict] = {}
    for (_, i, j, reply), a in zip(deep_lines(rows, replies), answers, strict=True):
        after.setdefault(i, {})[rows[i]["top"][j][0], reply] = a["top"]
    held = []
    for i, r in enumerate(rows):
        if r["rating"] != 1500:
            continue
        names, board = [m for m, _ in r["top"]], board_of(r)

        def propose(line):
            first = line[0].uci()
            top = replies[i * k + names.index(first)]["top"] if len(line) == 1 else after[i][first, line[1].uci()]
            return [(chess.Move.from_uci(m), p) for m, p in top]
        moves = [chess.Move.from_uci(m) for m in names]
        got = MaxCalculation(ev, propose, Settings(prune=False, captures="settle"), Ledger()).run(board, moves, moves[0], DEEP)
        material[i] = [max(-3000, min(3000, got.scores[m])) for m in moves]
        if r["split"] == "val":
            held.append(json.dumps({"fen": board.fen(), "rating": r["rating"], "top": r["top"], "scores": r["scores"],
                                    "replies": [replies[i * k + j]["top"][:5] for j in range(k)],
                                    "answers": {f"{m} {x}": top[:3] for (m, x), top in after.get(i, {}).items()}}) + "\n")
    _save(file, material=material)
    atomic_write_text(file.with_suffix(".val.jsonl"), "".join(held))


# --- fishtest ----------------------------------------------------------------

MOVE = re.compile(r"(?:\d+\.+\s*)?([A-Za-z][\w=+#-]*)\s*(?:\{([^}]*)\})?")
EVAL = re.compile(r"^([+-]?\d+\.\d+)/(\d+)")


def parse_san(board: chess.Board, san: str) -> chess.Move:
    """Fishtest castling moves from 2024-08-05 to 2025-02-24 may lack their + or #
    suffix; python-chess ignores the suffix, so stripping it is always safe."""
    return board.parse_san(san.rstrip("+#"))


def scored_moves(movetext: str) -> list[tuple[str, int | None]]:
    """[(san, centipawns for the mover or None)]; mate scores and book moves
    carry no number and give None."""
    out = []
    for san, comment in MOVE.findall(movetext):
        e = EVAL.match(comment.strip())
        out.append((san, round(100 * float(e.group(1))) if e else None))
    return out


def fishtest(file: Path, name: str, out: Path) -> dict:
    """Sample positions from one fishtest PGN into out/<name>.npz."""
    cfg, done = data_cfg()["fishtest"], out / f"{name}.npz"
    if done.exists():
        return {"file": name, "skipped": True}
    rng = random.Random(f"{data_cfg()['seed']} {name}")
    packed, scores, games, bad, n = [], [], [], 0, 0
    with gzip.open(file, "rt", encoding="utf-8", errors="replace") as f:
        for h, movetext in pgn_games(f):
            if n >= cfg["games_per_file"]:
                break
            if h.get("Variant", "Standard").lower() in ("fischerandom", "chess960"):
                continue
            moves = scored_moves(movetext)
            ok = [i for i, (_, s) in enumerate(moves) if s is not None and abs(s) <= cfg["max_abs_cp"]]
            ok = ok[cfg["min_ply_after_book"]:]
            if not ok:
                continue
            n += 1
            game = int.from_bytes(hashlib.blake2b(f"{name} {n}".encode(), digest_size=8).digest(), "little")
            pick = set(rng.sample(ok, min(cfg["per_game"], len(ok))))
            try:
                board = chess.Board(h["FEN"]) if "FEN" in h else chess.Board()
                for i, (san, s) in enumerate(moves[:max(pick) + 1]):
                    if i in pick:
                        packed.append(pack(board))
                        scores.append(s)
                        games.append(game)
                    board.push(parse_san(board, san))
            except (ValueError, AssertionError):
                bad += 1
    _save(done, root=np.frombuffer(b"".join(packed), np.uint8).reshape(-1, 33),
          score=np.array(scores, np.int16), game=np.array(games, np.uint64))
    return {"file": name, "games": n, "positions": len(scores), "unreadable_games": bad}


def fishtest_dates(folders: list[str]) -> list[str]:
    """The dates to sample: every `every_days` days, or the next date that has data."""
    cfg = data_cfg()["fishtest"]
    have = sorted(f for f in folders if re.fullmatch(r"\d\d-\d\d-\d\d", f) and cfg["from"] <= f <= cfg["to"])
    out, day = [], date.fromisoformat("20" + cfg["from"])
    while day <= date.fromisoformat("20" + cfg["to"]):
        if later := [f for f in have if f >= day.isoformat()[2:] and f not in out]:
            out.append(later[0])
        day += timedelta(days=cfg["every_days"])
    return out


def finish_fishtest(src: Path, out: Path, taken: np.ndarray) -> dict:
    """Merge, drop duplicates (also of `taken`, the Lichess keys), split, trim."""
    parts = [np.load(f) for f in sorted(src.glob("*.npz"))]
    root = np.concatenate([p["root"] for p in parts])
    score = np.concatenate([p["score"] for p in parts])
    game = np.concatenate([p["game"] for p in parts])
    keys = keys_of(root)
    order = np.random.default_rng(data_cfg()["seed"]).permutation(len(root))
    _, first = np.unique(keys[order], return_index=True)
    keep = order[np.sort(first)]
    keep = keep[~np.isin(keys[keep], taken)]
    unique = len(keep)
    keep = keep[:data_cfg()["fishtest"]["positions"]]
    uniq_games, inv = np.unique(game[keep], return_inverse=True)
    split = np.array([SPLITS.index(split_of(f"fishtest {g}")) for g in uniq_games], np.uint8)[inv]
    size = 1_000_000
    for i in range(0, len(keep), size):
        j = keep[i:i + size]
        _save(out / f"fishtest_{i // size:04d}.npz", root=root[j], score=score[j], game=game[j], split=split[i:i + size])
    return {"sampled": len(root), "unique": unique, "kept": len(keep)}


def keys_of(packed: np.ndarray) -> np.ndarray:
    return np.array([key(r.tobytes()) for r in packed], np.uint64)


# --- checks and manifest -----------------------------------------------------

def verify(folder: Path) -> dict:
    """Counts, and proof that no game or position is in two splits."""
    out, keys, splits, games = {}, [], [], {}
    for source in ("lichess", "fishtest"):
        g, s, r = [], [], []
        for f in sorted(folder.glob(f"{source}_*.npz")):
            z = np.load(f)
            keys.append(keys_of(z["root"]))
            g.append(z["game"])
            s.append(z["split"])
            if source == "lichess":
                r.append(z["rating"])
        if not g:
            continue
        g, s = np.concatenate(g), np.concatenate(s)
        splits.append(s)
        pairs = np.unique(np.stack([g, s.astype(np.uint64)]), axis=1)
        games[source] = {"games": int(len(np.unique(g))), "games_in_two_splits": int(pairs.shape[1] - len(np.unique(g)))}
        out[source] = {"positions": int(len(g)), **games[source],
                       "by_split": {n: int((s == i).sum()) for i, n in enumerate(SPLITS)}}
        if r:
            r = np.concatenate(r)
            out[source]["by_rating"] = {int(x): int((r == x).sum()) for x in np.unique(r)}
    k = np.concatenate(keys)
    out["duplicate_positions"] = int(len(k) - len(np.unique(k)))
    return out


def manifest(folder: Path, extra: dict) -> dict:
    files = {f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in sorted(folder.glob("*.npz"))}
    blob = json.dumps(files, sort_keys=True).encode()
    m = {"data_hash": hashlib.sha256(blob).hexdigest()[:12], "config": data_cfg(), **verify(folder), **extra, "files": files}
    atomic_write_text(folder / "manifest.json", json.dumps(m, indent=1))
    return m
