"""Resumable matches through fastchess.

A match between two players is split into chunks of colour-reversed pairs. Each
chunk is written to its own PGN only when complete (via a .part file), with a
ledger row recording its provenance, so a run that stops can be restarted and
skips finished chunks. Openings are taken sequentially from the pinned book, so
chunk i of every pairing uses the same openings.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

from . import players
from .config import RAW, ROOT, path, provenance
from .io import append_jsonl, atomic_write_text, read_jsonl


@dataclass
class MatchSpec:
    run: str              # results/raw/<run>/
    a: dict
    b: dict
    pairs: int            # colour-reversed game pairs in total
    pairs_per_chunk: int = 10
    concurrency: int = 6
    seed: int = 1
    opening_offset: int = 0
    maxmoves: int = 250

    @property
    def dir(self) -> Path:
        return RAW / self.run / f"{players.name(self.a)}__vs__{players.name(self.b)}"

    def spec(self) -> dict:
        return {"a": self.a, "b": self.b, "maxmoves": self.maxmoves,
                "opening_offset": self.opening_offset, "pairs_per_chunk": self.pairs_per_chunk}


def _chunk_cmd(m: MatchSpec, i: int, out: Path) -> list[str]:
    seed = m.seed * 100_003 + i
    start = 1 + m.opening_offset + i * m.pairs_per_chunk
    return [
        str(path("fastchess")),
        *players.fastchess_args(m.a, seed), *players.fastchess_args(m.b, seed + 50_000),
        "-each", "proto=uci", "restart=on",
        "-openings", f"file={path('book')}", "format=pgn", "order=sequential", f"start={start}",
        "-rounds", str(m.pairs_per_chunk), "-games", "2", "-repeat",
        "-concurrency", str(m.concurrency), "-maxmoves", str(m.maxmoves),
        "-recover", "-pgnout", f"file={out}", "notation=san",
    ]


def _reconcile_ledger(m: MatchSpec) -> None:
    """Append ledger rows for chunks committed just before a crash."""
    ledger = RAW / m.run / "ledger.jsonl"
    have = {(r["pair"], r["chunk"]) for r in read_jsonl(ledger)}
    for meta in sorted(m.dir.glob("chunk_*.json")):
        row = json.loads(meta.read_text())
        if (row["pair"], row["chunk"]) not in have and meta.with_suffix(".pgn").exists():
            append_jsonl(ledger, row)


def run_match(m: MatchSpec, verbose: bool = True) -> list[Path]:
    """Play every unfinished chunk. Safe to kill at any point and re-run.

    The commit point of a chunk is the rename of chunk_NNNN.pgn.part to
    chunk_NNNN.pgn. Its move logs and metadata are put in place just before it;
    a chunk without its .pgn is unfinished and replayed from scratch, discarding
    any partial PGN, move logs or metadata. Engines restart for every game, so a
    replayed chunk reproduces the same games.
    """
    m.dir.mkdir(parents=True, exist_ok=True)
    _reconcile_ledger(m)
    env = dict(os.environ, OMP_NUM_THREADS="1", PYTHONPATH=str(ROOT / "src"))
    n_chunks = -(-m.pairs // m.pairs_per_chunk)
    done = []
    for i in range(n_chunks):
        out = m.dir / f"chunk_{i:04d}.pgn"
        if out.exists():
            done.append(out)
            continue
        part = out.with_suffix(".pgn.part")
        moves_part, moves = m.dir / f"chunk_{i:04d}.moves.part", m.dir / f"chunk_{i:04d}.moves"
        meta = out.with_suffix(".json")
        part.unlink(missing_ok=True)
        meta.unlink(missing_ok=True)
        for d in (moves_part, moves):
            shutil.rmtree(d, ignore_errors=True)
        moves_part.mkdir()
        t0 = time.time()
        log = m.dir / f"chunk_{i:04d}.log"
        env["HCE_MOVELOG_DIR"] = str(moves_part)
        with log.open("w") as f:
            subprocess.run(_chunk_cmd(m, i, part), cwd=m.dir, env=env, stdout=f,
                           stderr=subprocess.STDOUT, check=True)
        text = part.read_text()
        games = text.count("[Result ")
        if games != 2 * m.pairs_per_chunk:
            raise RuntimeError(f"{part}: expected {2 * m.pairs_per_chunk} games, got {games}; see {log}")
        row = {"pair": m.dir.name, "chunk": i, "games": games,
               "time_forfeits": text.count('[Termination "time forfeit"]'),
               "seconds": round(time.time() - t0, 1), **provenance(m.spec(), m.seed)}
        atomic_write_text(meta, json.dumps(row))
        moves_part.rename(moves)
        with part.open("rb") as f:
            os.fsync(f.fileno())
        os.replace(part, out)  # commit
        append_jsonl(RAW / m.run / "ledger.jsonl", row)
        (m.dir / "config.json").unlink(missing_ok=True)
        if verbose:
            print(f"{m.dir.name} chunk {i + 1}/{n_chunks}: {games} games in {row['seconds']} s", flush=True)
        done.append(out)
    return done
