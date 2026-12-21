"""Manual check (about 3 minutes, real engines): kill a match mid-chunk, re-run it, and check the result is complete, unduplicated and identical to an uninterrupted run.

    python tests/resume_check.py
"""
import os, shutil, signal, subprocess, sys, time
from hce import players
from hce.config import RAW
from hce.matches import MatchSpec, run_match
from hce.io import read_jsonl

def spec(run):
    return MatchSpec(run=run, a=players.maia(1500), b=players.stockfish_nodes(2000), pairs=4, pairs_per_chunk=2, concurrency=4)

for run in ("resume-a", "resume-b"):
    shutil.rmtree(RAW / run, ignore_errors=True)

# Run A: start in a child process and kill its whole group partway through chunk 1.

p = subprocess.Popen([sys.executable, "-c", "import sys; sys.argv=['x']; from hce import players; from hce.matches import MatchSpec, run_match; "
                      "run_match(MatchSpec(run='resume-a', a=players.maia(1500), b=players.stockfish_nodes(2000), pairs=4, pairs_per_chunk=2, concurrency=4))"],
                     start_new_session=True)
d = spec("resume-a").dir
while not (d / "chunk_0000.pgn").exists():
    time.sleep(1)
time.sleep(8)   # now inside chunk 1
os.killpg(p.pid, signal.SIGKILL); p.wait()
print("after kill:", sorted(x.name for x in d.iterdir()))
run_match(spec("resume-a"), verbose=False)
run_match(spec("resume-a"), verbose=False)  # second re-run must do nothing
run_match(spec("resume-b"), verbose=False)  # uninterrupted reference

ledger = read_jsonl(RAW / "resume-a" / "ledger.jsonl")
print("ledger rows:", [(r["chunk"], r["games"]) for r in ledger])
assert sorted(r["chunk"] for r in ledger) == [0, 1], "ledger must have exactly one row per chunk"
leftovers = [x.name for x in d.iterdir() if x.name.endswith(".part")]
assert not leftovers, leftovers

def moves(run):
    import chess.pgn
    out = []
    for f in sorted(spec(run).dir.glob("chunk_*.pgn")):
        with open(f) as h:
            while (g := chess.pgn.read_game(h)):
                out.append((f.name, g.headers["Round"], g.headers["White"], [m.uci() for m in g.mainline_moves()]))
    return sorted(out)
same = moves("resume-a") == moves("resume-b")
print("games identical to an uninterrupted run:", same)
assert same
print("move logs:", {x.name: len(list(x.glob('*.jsonl'))) for x in d.glob('chunk_*.moves')})
print("RESUME TEST PASSED")
