"""Acceptance check: the hybrid player repeats its logged decisions on this machine.

Feeds finished games back to a fresh hybrid player with the same seed and compares
every move it chooses with the one it played then. Shows whether the platform or
a code change altered the player:

    python tests/replay_check.py RUN PAIR CHUNK [games]
"""
import json
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import chess.pgn

from hce import players
from hce.config import RAW, ROOT
from hce.io import read_jsonl

run, pair, chunk = sys.argv[1], sys.argv[2], int(sys.argv[3])
limit = int(sys.argv[4]) if len(sys.argv) > 4 else 10**6
m = re.fullmatch(r"hyb-maia(\d+)-k(\d)-every", pair.split("__vs__")[0])  # the ceiling player
p = players.hybrid(elo=int(m[1]), k=int(m[2]), trigger="every")
args = players.fastchess_args(p, 100_003 + chunk)
cmd = [sys.executable, "-m", "hce.hybrid", "--seed", str(100_003 + chunk)]


then = {}
for log in (RAW / run / pair / f"chunk_{chunk:04d}.moves").glob("*.jsonl"):
    for row in read_jsonl(log):
        then[row["fen"]] = row


def replay(game):
    logs = tempfile.mkdtemp()
    me = game.headers["White"].startswith("hyb")
    e = subprocess.Popen(cmd, cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
                         env={"PYTHONPATH": str(ROOT / "src"), "OMP_NUM_THREADS": "1", "HCE_MOVELOG_DIR": logs, "PATH": "/usr/bin:/bin"})
    def send(s):
        e.stdin.write(s + "\n")
        e.stdin.flush()
    send("uci")
    for a in args:
        if a.startswith("option."):
            k, _, v = a[7:].partition("=")
            send(f"setoption name {k} value {v}")
    send("ucinewgame")
    moves, same, n, first = [], 0, 0, None
    for node in game.mainline():
        if node.parent.turn() == me and "book" not in node.comment:
            send("position startpos moves " + " ".join(moves))
            send("go movetime 1000")
            while not (line := e.stdout.readline()).startswith("bestmove"):
                assert line, "engine died"
            n += 1
            ok = line.split()[1] == node.move.uci()
            same += ok
            if not ok and first is None:
                first = (len(moves), line.split()[1], node.move.uci())
        moves.append(node.move.uci())
    send("quit")
    e.wait()
    rows = [r for log in Path(logs).glob("*.jsonl") for r in read_jsonl(log) if r["fen"] in then]
    # Were the candidates the same wherever the choice was not?
    other = sum(r["top"] != then[r["fen"]]["top"] for r in rows)
    drift = max((abs(a - b) for r in rows if r["top"] == then[r["fen"]]["top"]
                 for a, b in zip(r["maia_policy"], then[r["fen"]]["maia_policy"])), default=0)
    return same, n, first, other, drift


games = []
with (RAW / run / pair / f"chunk_{chunk:04d}.pgn").open() as f:
    while (g := chess.pgn.read_game(f)) and len(games) < limit:
        games.append(g)
with ThreadPoolExecutor(4) as ex:
    out = list(ex.map(replay, games))
print(f"{run} {pair} chunk {chunk}: {sum(x[0] for x in out)} of {sum(x[1] for x in out)} moves repeated; "
      f"first differences (ply, now, then): {json.dumps([x[2] for x in out if x[2]][:6])}; "
      f"{sum(x[3] for x in out)} moves had other candidates, largest probability change {max(x[4] for x in out):.4f}")
