"""Everything that runs on Modal (ADR 0002). No other module imports modal.

    modal run -m hce.cloud::check                         # engines work in the image
    modal run --detach -m hce.cloud::play --jobs jobs.json
    python -m hce.cloud pull <run>                        # copy results to this Mac
    python -m hce.cloud cost <run>                        # what the run's chunks cost

A jobs file is a list of {"type": "rate", ...} (arguments of hce.rate.rate) and
{"type": "match", ...} (fields of MatchSpec). A small driver container runs the
jobs side by side and hands chunks to workers, so a detached run carries on with
the laptop closed. Chunks are the same as on the Mac: a worker plays one on its
own disk and copies it to the results volume, PGN last, so a pre-empted chunk is
simply replayed and a re-run skips what is finished.

Nothing secret goes into the image: only src/, agpl/, config/ and the pinned
requirements. Jobs use public models and data.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import modal

HOME = "/opt/hce"
REPO = Path(__file__).resolve().parents[2]
CPU, MEMORY = 4.0, 6144        # per worker: physical cores, MiB
GAMES_AT_ONCE = 6              # per worker
MAX_WORKERS = 60
# USD per physical core-second and GiB-second (modal.com/pricing, 12 December 2026).
CORE_SECOND, GIB_SECOND = 0.0000131, 0.00000222

app = modal.App("hce", include_source=False)  # src/ is in the image
results = modal.Volume.from_name("hce-results", create_if_missing=True)

base = (
    modal.Image.debian_slim(python_version="3.12")
    .apt_install("git")
    .uv_pip_install("uv")
    .add_local_file(REPO / "requirements.lock", f"{HOME}/requirements.lock", copy=True)
    .run_commands(f"uv pip install --system --torch-backend cpu -r {HOME}/requirements.lock")
    .add_local_file(REPO / "config/engines.toml", f"{HOME}/config/engines.toml", copy=True)
    .add_local_file(REPO / "scripts/fetch_engines.py", f"{HOME}/scripts/fetch_engines.py", copy=True)
    .run_commands(
        f"python {HOME}/scripts/fetch_engines.py --no-ordo && rm -rf {HOME}/engines/downloads",
        f"cd {HOME} && maia3-cache --model $(python -c \"import tomllib;"
        "print(tomllib.load(open('config/engines.toml','rb'))['maia3']['model'])\") > /dev/null",
    )
    .env({"PYTHONPATH": f"{HOME}/src", "OMP_NUM_THREADS": "1", "PYTHONUNBUFFERED": "1"})
)
image = (
    base.add_local_dir(REPO / "src", f"{HOME}/src", ignore=["**/__pycache__", "**/*.egg-info"])
    .add_local_dir(REPO / "agpl", f"{HOME}/agpl", ignore=["**/__pycache__"])
    .add_local_file(REPO / "config/costs.toml", f"{HOME}/config/costs.toml")
    .add_local_file(REPO / "config/calc.toml", f"{HOME}/config/calc.toml")
    .add_local_dir(REPO / "weights", f"{HOME}/weights")
)
VOL = Path("/vol")


def _spec(fields: dict):
    from hce.matches import MatchSpec
    return MatchSpec(**fields)


@app.function(image=image, cpu=CPU, memory=MEMORY, timeout=3 * 3600, retries=3,
              max_containers=MAX_WORKERS, volumes={str(VOL): results})
def chunk(fields: dict, i: int, commit: str) -> dict:
    """Play one chunk and commit it to the results volume; returns its row."""
    os.environ["HCE_COMMIT"] = commit
    from hce import matches
    m = _spec(fields | {"concurrency": GAMES_AT_ONCE})
    stem, dest = f"chunk_{i:04d}", VOL / m.run / m.dir.name
    results.reload()
    if (dest / f"{stem}.pgn").exists():
        return json.loads((dest / f"{stem}.json").read_text())
    row = matches.play_chunk(m, i)
    row["usd"] = round(row["seconds"] * row["attempts"] * (CPU * CORE_SECOND + MEMORY / 1024 * GIB_SECOND), 4)
    (m.dir / f"{stem}.json").write_text(json.dumps(row))
    dest.mkdir(parents=True, exist_ok=True)
    shutil.rmtree(dest / f"{stem}.moves", ignore_errors=True)
    shutil.copytree(m.dir / f"{stem}.moves", dest / f"{stem}.moves")
    for ext in ("log", "json", "pgn"):  # the PGN marks the chunk as finished
        shutil.copy2(m.dir / f"{stem}.{ext}", dest / f"{stem}.{ext}")
    results.commit()
    return row


@app.function(image=image, cpu=0.25, memory=1024, timeout=24 * 3600, retries=3,
              volumes={str(VOL): results})
def drive(jobs: list[dict], commit: str, max_usd: float) -> list[dict]:
    """Run jobs side by side; results live on the volume, so this can restart.
    Starts no new chunks once this run's chunks have cost max_usd."""
    os.environ["HCE_COMMIT"] = commit
    from concurrent.futures import ThreadPoolExecutor
    from hce import matches, rate, ratings
    matches.RAW = rate.RAW = VOL  # read and write results on the volume

    spent = []

    def play(tasks: list[tuple[dict, int]]) -> None:
        if sum(spent) >= max_usd:
            raise RuntimeError(f"stopped at the ${max_usd} limit for this run")
        rows = list(chunk.starmap([(f, i, commit) for f, i in tasks]))
        results.reload()
        spent.extend(r.get("usd", 0) for r in rows)
        print(f"{len(rows)} chunks of {rows[0]['pair']}: ${sum(r.get('usd', 0) for r in rows):.2f}")

    def run(job: dict) -> dict:
        job = dict(job)
        if job.pop("type") == "rate":
            return rate.rate_many(**job, play=play)
        m = _spec(job)
        play([(job, i) for i in range(-(-m.pairs // m.pairs_per_chunk))])
        est = ratings.fit(sorted(m.dir.glob("chunk_*.pgn"))) if "sf" in m.dir.name else {}
        return {"match": m.dir.name, "ratings": est}

    with ThreadPoolExecutor(len(jobs)) as ex:
        out = list(ex.map(run, jobs))
    for o in out:
        print(json.dumps(o))
    return out


@app.function(image=image, cpu=1.0, memory=2048, timeout=600)
def check_image() -> str:
    """Every engine starts and answers, and Maia-3 plays a move."""
    from hce.config import PLATFORM, path
    from hce.hybrid import MaiaClient
    out = [PLATFORM]
    for e in ("stockfish", "fastchess"):
        arg = ["bench"] if e == "stockfish" else ["--version"]
        r = subprocess.run([str(path(e)), *arg], capture_output=True, text=True, timeout=300)
        out.append(f"{e}: " + (r.stdout + r.stderr).strip().splitlines()[-1])
    maia = MaiaClient(1500, seed=1)
    out.append(f"maia3: {maia.query('position startpos moves e2e4')}")
    maia.close()
    return "\n".join(out)


@app.local_entrypoint()
def check():
    print(check_image.remote())


@app.local_entrypoint()
def play(jobs: str, max_usd: float = 10.0):
    """Start the jobs in a file and wait; with --detach they outlive this process.
    Above $10, get Tycho's agreement first."""
    sys.path.insert(0, str(REPO / "src"))
    from hce.config import git_commit
    commit = git_commit()
    if commit.endswith("-dirty"):
        sys.exit("commit your changes first: results record the commit they came from")
    print(json.dumps(drive.remote(json.loads(Path(jobs).read_text()), commit, max_usd), indent=1))


def pull(run: str) -> None:
    """Copy a run from the results volume into results/raw and repair its ledger."""
    from hce.config import RAW
    from hce.io import append_jsonl, read_jsonl
    RAW.mkdir(parents=True, exist_ok=True)
    subprocess.run([str(Path(sys.executable).parent / "modal"), "volume", "get", "--force",
                    "hce-results", run, str(RAW)], check=True)
    ledger = RAW / run / "ledger.jsonl"
    have = {(r["pair"], r["chunk"]) for r in read_jsonl(ledger)}
    for meta in sorted((RAW / run).glob("*/chunk_*.json")):
        row = json.loads(meta.read_text())
        if (row["pair"], row["chunk"]) not in have and meta.with_suffix(".pgn").exists():
            append_jsonl(ledger, row)
    cost(run)


def cost(run: str) -> None:
    from hce.config import RAW
    from hce.io import read_jsonl
    rows = read_jsonl(RAW / run / "ledger.jsonl")
    games = sum(r["games"] for r in rows)
    print(f"{run}: {len(rows)} chunks, {games} games, {sum(r['time_forfeits'] for r in rows)} forfeits, "
          f"${sum(r.get('usd', 0) for r in rows):.2f} on Modal (estimate from list prices)")


if __name__ == "__main__":
    {"pull": pull, "cost": cost}[sys.argv[1]](sys.argv[2])
