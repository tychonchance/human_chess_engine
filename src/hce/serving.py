"""Many games sharing one batched intuition model.

    python -m hce.serving jobs.json        # run a jobs file on this machine

`maia_server` starts the AGPL server program (agpl/maia_policy/maia_policy_server.py)
and points every hybrid player started meanwhile at it, through the environment
variable HCE_MAIA_SOCKET. `play_tasks` plays chunks side by side, so that the
model always has a full batch. hce.cloud uses both on Modal's graphics cards.
"""

from __future__ import annotations

import json
import os
import random
import socket
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, nullcontext
from pathlib import Path

import chess

from . import players
from .config import ROOT, engines_cfg
from .matches import MatchSpec, finished, play_chunk, reconcile_ledger

SERVER = ROOT / "agpl" / "maia_policy" / "maia_policy_server.py"
HISTORY = 8  # positions the model sees


def can_share(p: dict) -> bool:
    """Players whose intuition can come from the shared server: it gives move
    probabilities, not the value head's scores."""
    return p["kind"] == "hybrid" and p.get("decider") in ("calc", "first") \
        and p.get("trigger") in ("every", "policy", "rule")


@contextmanager
def maia_server(device: str, batch: int = 64):
    folder = tempfile.mkdtemp(prefix="hce", dir="/tmp")  # socket paths must be short
    sock = f"{folder}/maia"
    maia = players.maia(1500) | {"device": device}  # every request names its own level
    cmd = [sys.executable, str(SERVER), sock, "--batch", str(batch), "--", *players.maia_command(maia, 0)[1:]]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, text=True)
    try:
        if p.stdout.readline().strip() != "ready":
            raise RuntimeError("the Maia-3 server did not start")
        os.environ["HCE_MAIA_SOCKET"] = sock
        yield sock
    finally:
        os.environ.pop("HCE_MAIA_SOCKET", None)
        p.terminate()
        p.wait()


def connect(path: str, patience: float = 60) -> socket.socket:
    """Connect to the server, trying again while it refuses: macOS lets only 128
    connections wait at once, and several chunks starting together make more."""
    deadline = time.monotonic() + patience
    while True:
        conn = socket.socket(socket.AF_UNIX)
        try:
            conn.connect(path)
            return conn
        except (ConnectionRefusedError, BlockingIOError):  # macOS, Linux
            conn.close()
            if time.monotonic() > deadline:
                raise
            time.sleep(random.uniform(0.05, 0.5))


class SharedMaia:
    """The hybrid player's side of the connection."""

    def __init__(self, path: str, elo: int, seed: int):
        conn = connect(path)
        self.f, self.elo, self.seed = conn.makefile("rwb"), elo, seed

    def query(self, board: chess.Board) -> tuple[str, list[tuple[str, float]]]:
        """(sampled move, [(move, probability)] likeliest first)."""
        b, moves = board.copy(stack=HISTORY), []
        while b.move_stack and len(moves) < HISTORY - 1:
            moves.append(b.pop().uci())
        self.f.write(f"position fen {b.fen()} moves {' '.join(reversed(moves))}\n"
                     f"go elo {self.elo} seed {self.seed}\n".encode())
        self.f.flush()
        value, policy, best = (self.f.readline().decode().split() for _ in range(3))
        if not best:
            raise RuntimeError("the Maia-3 server stopped")
        self.value, policy = float(value[3]), policy[3:]  # expected score for the side to move
        return best[1], [(policy[i], float(policy[i + 1])) for i in range(0, len(policy), 2)]

    def close(self) -> None:
        self.f.close()


def play_tasks(tasks: list[tuple[dict, int]], at_once: int = 3) -> list[dict]:
    """Play (MatchSpec fields, chunk number) pairs, `at_once` side by side."""
    def one(task):
        fields, i = task
        m = MatchSpec(**fields)
        m.concurrency = 2 * m.pairs_per_chunk  # all of the chunk's games at once
        if not finished(m, i):
            play_chunk(m, i)
        return json.loads((m.dir / f"chunk_{i:04d}.json").read_text())
    with ThreadPoolExecutor(at_once) as ex:
        rows = list(ex.map(one, tasks))
    for fields in {json.dumps(f, sort_keys=True) for f, _ in tasks}:
        reconcile_ledger(MatchSpec(**json.loads(fields)))
    return rows


def run_job(job: dict, play) -> dict:
    """One entry of a jobs file: {"type": "rate" | "sprt" | "match", ...}."""
    from . import rate, ratings, sprt
    job = dict(job)
    kind = job.pop("type")
    if kind != "match":
        return (rate.rate_many if kind == "rate" else sprt.test)(**job, play=play)
    side_by_side = job.pop("chunks", None)  # fewer at once, for players that run several engines
    m = MatchSpec(**job)
    tasks = [(job, i) for i in range(-(-m.pairs // m.pairs_per_chunk))]
    for i in range(0, len(tasks), side_by_side or len(tasks)):
        play(tasks[i:i + (side_by_side or len(tasks))])
    table = ratings.score_table(sorted(m.dir.glob("chunk_*.pgn")))
    return {"match": m.dir.name, "white_points": {f"{w} - {b}": t for (w, b), t in table.items()}}


if __name__ == "__main__":
    jobs = json.loads(Path(sys.argv[1]).read_text())
    needs_maia = any(isinstance(p, dict) and p.get("kind") == "hybrid" and not p.get("nodes")
                     for j in jobs for p in j.values())
    with maia_server(engines_cfg()["maia3"].get("shared_device", "mps" if sys.platform == "darwin" else "cpu")) \
            if needs_maia else nullcontext():
        for j in jobs:
            print(json.dumps(run_job(j, play_tasks)), flush=True)
