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
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

from . import players
from .config import RAW, ROOT, path, provenance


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
        "-each", "proto=uci",
        "-openings", f"file={path('book')}", "format=pgn", "order=sequential", f"start={start}",
        "-rounds", str(m.pairs_per_chunk), "-games", "2", "-repeat",
        "-concurrency", str(m.concurrency), "-maxmoves", str(m.maxmoves),
        "-recover", "-pgnout", f"file={out}", "notation=san",
    ]


def run_match(m: MatchSpec, verbose: bool = True) -> list[Path]:
    m.dir.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, OMP_NUM_THREADS="1", PYTHONPATH=str(ROOT / "src"))
    n_chunks = -(-m.pairs // m.pairs_per_chunk)
    done = []
    for i in range(n_chunks):
        out = m.dir / f"chunk_{i:04d}.pgn"
        if out.exists():
            done.append(out)
            continue
        part = out.with_suffix(".pgn.part")
        part.unlink(missing_ok=True)
        t0 = time.time()
        log = m.dir / f"chunk_{i:04d}.log"
        env["HCE_MOVELOG_DIR"] = str(m.dir)
        with log.open("w") as f:
            subprocess.run(_chunk_cmd(m, i, part), cwd=m.dir, env=env, stdout=f,
                           stderr=subprocess.STDOUT, check=True)
        games = part.read_text().count("[Result ")
        if games != 2 * m.pairs_per_chunk:
            raise RuntimeError(f"{part}: expected {2 * m.pairs_per_chunk} games, got {games}; see {log}")
        part.rename(out)
        forfeits = part.read_text().count('[Termination "time forfeit"]')
        row = {"pair": m.dir.name, "chunk": i, "games": games, "time_forfeits": forfeits, "seconds": round(time.time() - t0, 1),
               **provenance(m.spec(), m.seed)}
        with (RAW / m.run / "ledger.jsonl").open("a") as f:
            f.write(json.dumps(row) + "\n")
        if verbose:
            print(f"{m.dir.name} chunk {i + 1}/{n_chunks}: {games} games in {row['seconds']} s", flush=True)
        done.append(out)
    return done
