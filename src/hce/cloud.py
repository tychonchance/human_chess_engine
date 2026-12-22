"""Everything that runs on Modal (ADR 0002). No other module imports modal.

    modal run -m hce.cloud::check             # engines work in the image
    python -m hce.cloud play jobs.json [usd]  # start matches; prints a call id
    python -m hce.cloud data                  # build the datasets of config/data.toml
    python -m hce.cloud tree                  # the positions a calculation scores (Phase 2)
    python -m hce.cloud status [call id]      # has it finished, and with what result
    python -m hce.cloud pull <run>            # copy match results to this Mac
    python -m hce.cloud pull-data [phase2]    # copy the finished datasets to this Mac
    python -m hce.cloud cost <run>            # what the run's chunks cost

`play` and `data` deploy the current commit and start it on Modal, so nothing
depends on this machine afterwards. A jobs file is a list of {"type": "rate", ...}
(arguments of hce.rate.rate_many), {"type": "sprt", ...} (hce.sprt.test) and
{"type": "match", ...} (fields of MatchSpec). A small driver container runs the
jobs side by side and hands chunks to workers. Chunks are the same as on the Mac:
a worker plays one on its own disk and copies it to the results volume, PGN last,
so a pre-empted chunk is simply replayed and a re-run skips what is finished.

Nothing secret goes into the image: only src/, agpl/, config/ and the pinned
requirements. Jobs use public models and data.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import threading
import traceback
from pathlib import Path

import modal

HOME = "/opt/hce"
REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "src"))
CPU, MEMORY = 4.0, 6144        # per worker: physical cores, MiB
GAMES_AT_ONCE = 6              # per worker
MAX_WORKERS = 60
# USD per physical core-second and GiB-second (modal.com/pricing, 12 December 2026).
CORE_SECOND, GIB_SECOND = 0.0000131, 0.00000222
# Matches whose hybrid players all calculate by hand share one Maia-3 on a
# graphics card: many games at once, about a tenth of the cost (hce.serving).
GPU, GPU_SECOND, GPU_CPU, GPU_MEMORY = "L4", 0.000222, 8.0, 12288
GPU_CHUNKS = 6                 # chunks played side by side on one card
MAX_GPUS = 6

app = modal.App("hce", include_source=False)  # src/ is in the image
results = modal.Volume.from_name("hce-results", create_if_missing=True)
datasets = modal.Volume.from_name("hce-data", create_if_missing=True)


def commit_env() -> dict:
    """The commit this deployment was made from, for every result row."""
    if not modal.is_local():
        return {}
    from hce.config import git_commit
    return {"HCE_COMMIT": git_commit()}


def build(torch_flag: str) -> modal.Image:
    """The engines, Maia-3 and the pinned packages; PyPI's own torch brings CUDA."""
    return (
        modal.Image.debian_slim(python_version="3.12")
        .apt_install("git")
        .uv_pip_install("uv")
        .add_local_file(REPO / "requirements.lock", f"{HOME}/requirements.lock", copy=True)
        .run_commands(f"uv pip install --system {torch_flag} -r {HOME}/requirements.lock")
        .add_local_file(REPO / "config/engines.toml", f"{HOME}/config/engines.toml", copy=True)
        .add_local_file(REPO / "scripts/fetch_engines.py", f"{HOME}/scripts/fetch_engines.py", copy=True)
        .run_commands(
            f"python {HOME}/scripts/fetch_engines.py --no-ordo && rm -rf {HOME}/engines/downloads",
            f"cd {HOME} && maia3-cache --model $(python -c \"import tomllib;"
            "print(tomllib.load(open('config/engines.toml','rb'))['maia3']['model'])\") > /dev/null",
        )
        .env({"PYTHONPATH": f"{HOME}/src", "OMP_NUM_THREADS": "1", "PYTHONUNBUFFERED": "1", **commit_env()})
        .add_local_dir(REPO / "src", f"{HOME}/src", ignore=["**/__pycache__", "**/*.egg-info"])
        .add_local_dir(REPO / "agpl", f"{HOME}/agpl", ignore=["**/__pycache__"])
        .add_local_file(REPO / "config/costs.toml", f"{HOME}/config/costs.toml")
        .add_local_file(REPO / "config/calc.toml", f"{HOME}/config/calc.toml")
        .add_local_file(REPO / "config/train.toml", f"{HOME}/config/train.toml")  # wdl_scale, for hce.hybrid
        .add_local_file(REPO / "config/data.toml", f"{HOME}/config/data.toml")
        .add_local_file(REPO / "config/anchors.toml", f"{HOME}/config/anchors.toml")
        .add_local_dir(REPO / "weights", f"{HOME}/weights")
    )


image = build("--torch-backend cpu")
VOL, DATA = Path("/vol"), Path("/data")


def _spec(fields: dict):
    from hce.matches import MatchSpec
    return MatchSpec(**fields)


def stored(fields: dict, i: int) -> dict | None:
    """The row of a chunk that is already on the results volume."""
    m = _spec(fields)
    f = VOL / m.run / m.dir.name / f"chunk_{i:04d}"
    return json.loads(f.with_suffix(".json").read_text()) if f.with_suffix(".pgn").exists() else None


def play_and_store(fields: dict, i: int, games_at_once: int, usd_per_second: float) -> dict:
    """Play one chunk on this worker's disk, then copy it to the results volume."""
    from hce import matches
    m = _spec(fields | {"concurrency": games_at_once})
    stem, dest = f"chunk_{i:04d}", VOL / m.run / m.dir.name
    row = matches.play_chunk(m, i)
    row["usd"] = round(row["seconds"] * row["attempts"] * usd_per_second, 4)
    (m.dir / f"{stem}.json").write_text(json.dumps(row))
    dest.mkdir(parents=True, exist_ok=True)
    shutil.rmtree(dest / f"{stem}.moves", ignore_errors=True)
    shutil.copytree(m.dir / f"{stem}.moves", dest / f"{stem}.moves")
    for ext in ("log", "json", "pgn"):  # the PGN marks the chunk as finished
        shutil.copy2(m.dir / f"{stem}.{ext}", dest / f"{stem}.{ext}")
    results.commit()
    return row


@app.function(image=image, cpu=CPU, memory=MEMORY, timeout=3 * 3600, retries=3,
              max_containers=MAX_WORKERS, scaledown_window=15, volumes={str(VOL): results})
def chunk(fields: dict, i: int) -> dict:
    """Play one chunk and commit it to the results volume; returns its row."""
    results.reload()
    return stored(fields, i) or play_and_store(fields, i, GAMES_AT_ONCE, CPU * CORE_SECOND + MEMORY / 1024 * GIB_SECOND)


@app.function(image=build(""), gpu=GPU, cpu=GPU_CPU, memory=GPU_MEMORY, timeout=3 * 3600, retries=3,
              max_containers=MAX_GPUS, scaledown_window=15, volumes={str(VOL): results})
def chunks_gpu(tasks: list[tuple[dict, int]]) -> list[dict]:
    """Play several chunks side by side around one Maia-3 on a graphics card."""
    from concurrent.futures import ThreadPoolExecutor
    from hce.serving import maia_server
    results.reload()
    rows = [stored(*t) for t in tasks]
    todo = [t for t, r in zip(tasks, rows) if r is None]
    rows = [r for r in rows if r]
    if todo:
        rate = (GPU_SECOND + GPU_CPU * CORE_SECOND + GPU_MEMORY / 1024 * GIB_SECOND) / len(todo)
        with maia_server("cuda", batch=128), ThreadPoolExecutor(len(todo)) as ex:
            rows += ex.map(lambda t: play_and_store(*t, 2 * _spec(t[0]).pairs_per_chunk, rate), todo)
    return rows


@app.function(image=image, cpu=0.25, memory=1024, timeout=24 * 3600, retries=3,
              volumes={str(VOL): results})
def drive(jobs: list[dict], max_usd: float) -> list[dict]:
    """Run jobs side by side; results live on the volume, so this can restart.
    Starts no new chunks once these runs' chunks have cost max_usd, counting what
    earlier attempts spent."""
    from concurrent.futures import ThreadPoolExecutor
    from hce import matches, rate
    from hce.serving import can_share, run_job
    matches.RAW = rate.RAW = VOL  # read and write results on the volume

    spent = [json.loads(f.read_text()).get("usd", 0) for run in {j["run"] for j in jobs}
             for f in (VOL / run).glob("*/chunk_*.json")]

    # The volume cannot be reloaded while any job is reading it, so jobs hold this
    # lock except while their chunks are being played.
    lock = threading.Lock()

    def play(tasks: list[tuple[dict, int]]) -> None:
        if sum(spent) >= max_usd:
            raise RuntimeError(f"stopped at the ${max_usd} limit for this run")
        lock.release()
        try:
            if any(can_share(tasks[0][0][k]) for k in "ab"):
                rows = [r for group in chunks_gpu.map([tasks[i:i + GPU_CHUNKS] for i in range(0, len(tasks), GPU_CHUNKS)])
                        for r in group]
            else:
                rows = list(chunk.starmap(tasks))
        finally:
            lock.acquire()
        results.reload()
        spent.extend(r.get("usd", 0) for r in rows)
        print(f"{len(rows)} chunks of {rows[0]['pair']}: ${sum(r.get('usd', 0) for r in rows):.2f}")

    def attempt(job: dict) -> dict:
        with lock:
            try:
                out = run_job(job, play)
            except Exception as e:  # one job's failure must not hide or stop the others
                traceback.print_exc()
                out = {"job": job, "error": f"{type(e).__name__}: {e}"}
        print(json.dumps(out), flush=True)
        return out

    with ThreadPoolExecutor(len(jobs)) as ex:
        out = list(ex.map(attempt, jobs))
    results.commit()  # ratings.jsonl
    if failed := [o for o in out if "error" in o]:
        raise RuntimeError(f"{len(failed)} of {len(jobs)} jobs failed: {failed}")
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


# --- datasets -----------------------------------------------------------------

@app.function(image=image, cpu=1.0, memory=2048, timeout=6 * 3600, retries=2, volumes={str(DATA): datasets})
def data_extract(month: str) -> dict:
    from hce import data
    meta = data.extract(month, DATA / "months")
    datasets.commit()
    return meta


@app.function(image=image, cpu=1.0, memory=8192, timeout=3600, retries=2, volumes={str(DATA): datasets})
def data_collate() -> int:
    from hce import data
    datasets.reload()
    n = data.collate(DATA / "months", DATA / "shards")
    datasets.commit()
    return n


@app.function(image=build(""), gpu="T4", cpu=4.0, memory=8192, timeout=3 * 3600, retries=3,
              max_containers=4, volumes={str(DATA): datasets})
def data_candidates(shards: list[int]) -> float:
    """The intuition model's candidates, from the AGPL batch program."""
    import time
    from hce import players
    from hce.data import HISTORY, data_cfg
    datasets.reload()
    t0, folder = time.time(), DATA / "shards"
    for i in shards:
        out = folder / f"{i:04d}.candidates.jsonl"
        if out.exists():
            continue
        src = Path(f"/tmp/{i}.in")
        with (folder / f"{i:04d}.positions.jsonl").open() as f, src.open("w") as g:
            for row in map(json.loads, f):
                assert len(row["moves"]) <= HISTORY
                g.write(json.dumps({"fen": row["fen"], "moves": row["moves"], "elo": row["rating"]}) + "\n")
        maia = players.maia(1500) | {"device": "cuda"}
        subprocess.run([sys.executable, f"{HOME}/agpl/maia_policy/maia_policy_batch.py", str(src), f"/tmp/{i}.out",
                        "--top", str(data_cfg()["label"]["candidates"]), "--batch", "512", "--workers", "6",
                        "--", *players.maia_command(maia, 1)[1:]], check=True)
        shutil.copy2(f"/tmp/{i}.out", out.with_suffix(".part"))
        out.with_suffix(".part").replace(out)
        datasets.commit()
    return time.time() - t0


@app.function(image=image, cpu=1.0, memory=1024, timeout=2 * 3600, retries=3, max_containers=100,
              volumes={str(DATA): datasets})
def data_label(shard: int) -> float:
    import time
    from hce import data
    datasets.reload()
    t0 = time.time()
    data.label(shard, DATA / "shards")
    data.pack_lichess(shard, DATA / "shards", DATA / "phase1")
    datasets.commit()
    return time.time() - t0


@app.function(image=image, cpu=1.0, memory=2048, timeout=2 * 3600, retries=3, max_containers=30,
              volumes={str(DATA): datasets})
def data_fishtest(date: str) -> list[dict]:
    """Sample the two largest standard-chess files of one date."""
    from huggingface_hub import HfApi, hf_hub_download
    from hce import data
    repo, out = "official-stockfish/fishtest_pgns", DATA / "fishtest"
    files = [f for f in HfApi().list_repo_tree(repo, path_in_repo=date, repo_type="dataset", recursive=True)
             if f.path.endswith(".pgn.gz")]
    rows = []
    for f in sorted(files, key=lambda f: -f.size)[:4]:
        if sum(r.get("positions", 1) > 0 for r in rows) == 2:
            break
        name = f"{date}_{Path(f.path).name.removesuffix('.pgn.gz')}"
        local = hf_hub_download(repo, f.path, repo_type="dataset", local_dir="/tmp/fishtest")
        rows.append(data.fishtest(Path(local), name, out))
        Path(local).unlink()
    datasets.commit()
    return rows


@app.function(image=image, cpu=1.0, memory=16384, timeout=3 * 3600, retries=2, volumes={str(DATA): datasets})
def data_finish(extra: dict) -> dict:
    import numpy as np
    from hce import data
    datasets.reload()
    out = DATA / "phase1"
    if not list(out.glob("fishtest_*.npz")):
        taken = np.concatenate([data.keys_of(np.load(f)["root"]) for f in sorted(out.glob("lichess_*.npz"))])
        extra["fishtest_merge"] = data.finish_fishtest(DATA / "fishtest", out, taken)
    m = data.manifest(out, extra)
    datasets.commit()
    m.pop("files")
    return m


@app.function(image=build(""), gpu="A10", cpu=8.0, memory=12288, timeout=3 * 3600, retries=3,
              max_containers=4, scaledown_window=15, volumes={str(DATA): datasets})
def tree_replies(shards: list[int], step: str) -> float:
    """The intuition model's `replies` to every candidate, or the player's `answers`
    to those replies, from the AGPL batch program."""
    import time
    from hce import data, players
    from hce.io import read_jsonl
    datasets.reload()
    t0, folder, out = time.time(), DATA / "shards", DATA / "tree"
    todo = [i for i in shards if not (out / f"{i:04d}.{step}.jsonl").exists()]
    if not todo:
        return 0.0
    sizes = []
    with open("/tmp/in", "w") as g:  # one run of the program, so that the model loads once
        for i in todo:
            rows = data.tree_rows(i, folder)
            if step == "replies":
                reqs = data.tree_requests(rows)
            else:
                replies = read_jsonl(out / f"{i:04d}.replies.jsonl")
                reqs = [{"fen": r["fen"], "moves": [*r["moves"], r["top"][j][0], reply], "elo": r["rating"]}
                        for r, _, j, reply in data.deep_lines(rows, replies)]
            sizes.append(len(reqs))
            g.writelines(json.dumps(r) + "\n" for r in reqs)
    maia = players.maia(1500) | {"device": "cuda"}
    subprocess.run([sys.executable, f"{HOME}/agpl/maia_policy/maia_policy_batch.py", "/tmp/in", "/tmp/out",
                    "--top", "5", "--batch", "512", "--workers", "14",
                    "--", *players.maia_command(maia, 1)[1:]], check=True)
    out.mkdir(exist_ok=True)
    with open("/tmp/out") as f:
        for i, n in zip(todo, sizes):
            tmp = out / f"{i:04d}.part"
            tmp.write_text("".join(next(f) for _ in range(n)))
            tmp.replace(out / f"{i:04d}.{step}.jsonl")
    datasets.commit()
    return time.time() - t0


@app.function(image=image, cpu=1.0, memory=2048, timeout=3600, retries=3, max_containers=80,
              scaledown_window=15, volumes={str(DATA): datasets})
def tree_pack(shard: int) -> int:
    from hce import data
    from hce.io import read_jsonl
    file = DATA / "phase2" / f"calc_{shard:04d}.npz"
    datasets.reload()
    rows = data.tree_rows(shard, DATA / "shards")
    if not file.with_suffix(".val.jsonl").exists():
        file.parent.mkdir(exist_ok=True)
        data.pack_tree(rows, read_jsonl(DATA / "tree" / f"{shard:04d}.replies.jsonl"), file)
        datasets.commit()
    return len(rows)


@app.function(image=image, cpu=1.0, memory=3072, timeout=3600, retries=3, max_containers=80,
              scaledown_window=15, volumes={str(DATA): datasets})
def deep_pack(shard: int) -> None:
    from hce import data
    from hce.io import read_jsonl
    file = DATA / "phase2" / f"deep_{shard:04d}.npz"
    datasets.reload()
    if not file.with_suffix(".val.jsonl").exists():
        replies, answers = (read_jsonl(DATA / "tree" / f"{shard:04d}.{s}.jsonl") for s in ("replies", "answers"))
        data.pack_deep(data.tree_rows(shard, DATA / "shards"), replies, answers, file)
        datasets.commit()


@app.function(image=image, cpu=0.125, memory=512, timeout=24 * 3600, retries=2, volumes={str(DATA): datasets})
def tree_drive(limit: int = 0) -> dict:
    """The positions that a 3 x 3 calculation scores, for every labelled position
    where the player would calculate, and material counted at the end of deeper lines."""
    import time
    t0 = time.time()
    shards = list(range(json.loads((DATA / "shards/shards.json").read_text())["shards"]))[:limit or None]
    parts = [shards[i::4] for i in range(4) if shards[i::4]]
    gpu = []
    for step in ("replies", "answers"):
        gpu += tree_replies.starmap([(p, step) for p in parts])
        print(f"{step}: {sum(gpu):.0f} GPU-seconds so far, {time.time() - t0:.0f} s")
    rows = list(tree_pack.map(shards))
    list(deep_pack.map(shards))
    info = {"shards": len(shards), "positions": sum(rows), "gpu_seconds": round(sum(gpu)), "seconds": round(time.time() - t0)}
    print(json.dumps(info))
    return info


@app.function(image=image, cpu=0.125, memory=512, timeout=24 * 3600, retries=2, volumes={str(DATA): datasets})
def data_drive(limit: int = 0) -> dict:
    """Build both datasets. `limit` > 0 stops after that many Lichess shards and
    fishtest dates: a timing sample whose files the full run then reuses."""
    import time
    from huggingface_hub import HfApi
    from hce.data import data_cfg, fishtest_dates
    t0, cfg = time.time(), data_cfg()
    folders = [f.path for f in HfApi().list_repo_tree("official-stockfish/fishtest_pgns", repo_type="dataset")]
    dates = fishtest_dates(folders)
    fish_calls = [data_fishtest.spawn(d) for d in (dates[-limit:] if limit else dates)]
    months = list(data_extract.map(cfg["lichess"]["months"]))
    print(f"extracted {months} after {time.time() - t0:.0f} s")
    shards = list(range(data_collate.remote()))[:limit or None]
    gpu = list(data_candidates.map([shards[i::4] for i in range(4) if shards[i::4]]))
    print(f"{len(shards)} shards have candidates: {sum(gpu):.0f} GPU-seconds")
    cpu = list(data_label.map(shards))
    print(f"labelled in {sum(cpu) / 3600:.2f} core-hours")
    fish_rows = [r for c in fish_calls for r in c.get()]
    info = {"months": months, "gpu_seconds": round(sum(gpu)), "label_core_seconds": round(sum(cpu)),
            "fishtest_files": len(fish_rows), "fishtest_unreadable_games": sum(r.get("unreadable_games", 0) for r in fish_rows),
            "fishtest_sampled": sum(r.get("positions", 0) for r in fish_rows), "seconds": round(time.time() - t0)}
    print(json.dumps(info))
    return info if limit else data_finish.remote(info)


# --- this Mac -------------------------------------------------------------------

def start(function: str, *args) -> None:
    """Deploy the current commit and start one function on Modal."""
    from hce.config import RAW, git_commit
    from hce.io import append_jsonl
    if git_commit().endswith("-dirty"):
        sys.exit("commit your changes first: results record the commit they came from")
    subprocess.run([str(Path(sys.executable).parent / "modal"), "deploy", "-m", "hce.cloud"], check=True, cwd=REPO,
                   stdout=subprocess.DEVNULL)
    call = modal.Function.from_name("hce", function).spawn(*args)
    append_jsonl(RAW / "modal_calls.jsonl", {"id": call.object_id, "function": function, "commit": git_commit(),
                                                 "args": args})
    print(call.object_id)


def status(call: str | None = None) -> None:
    from hce.config import RAW
    from hce.io import read_jsonl
    for c in [r for r in read_jsonl(RAW / "modal_calls.jsonl") if call in (None, r["id"])]:
        try:
            out = json.dumps(modal.FunctionCall.from_id(c["id"]).get(timeout=0), indent=1 if call else None)
        except TimeoutError:
            out = "running"
        except Exception as e:  # the remote error, whatever it was
            out = f"FAILED: {type(e).__name__}: {e}"
        print(c["id"], c["function"], out if call else out[:200])


def pull_data(folder: str = "phase1") -> None:
    from hce.config import ROOT
    subprocess.run([str(Path(sys.executable).parent / "modal"), "volume", "get", "--force", "hce-data", folder,
                    str(ROOT / "data")], check=True)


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


def main(cmd: str, *args: str) -> None:
    if cmd == "play":  # above $10, get Tycho's agreement first
        start("drive", json.loads(Path(args[0]).read_text()), float(args[1]) if len(args) > 1 else 10.0)
    elif cmd in ("data", "tree"):
        start(f"{cmd}_drive", int(args[0]) if args else 0)
    else:
        {"status": status, "pull": pull, "pull-data": pull_data, "cost": cost}[cmd](*args)


if __name__ == "__main__":
    main(*sys.argv[1:])
