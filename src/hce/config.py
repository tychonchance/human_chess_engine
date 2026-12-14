"""Paths, pinned configuration and provenance for every result row."""

from __future__ import annotations

import hashlib
import json
import os
import platform
import subprocess
import sys
import tomllib
from functools import cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
VENV_BIN = Path(sys.executable).parent  # .venv/bin, or the image's own on Modal
PLATFORM = f"{platform.system().lower()}-{platform.machine()}"
RESULTS = ROOT / "results"
RAW = RESULTS / "raw"


@cache
def engines_cfg() -> dict:
    return tomllib.loads((ROOT / "config/engines.toml").read_text())


@cache
def costs_cfg() -> dict:
    return tomllib.loads((ROOT / "config/costs.toml").read_text())


def path(key: str) -> Path:
    """Absolute path of a pinned binary or book, e.g. path('stockfish')."""
    c = engines_cfg()[key]
    c = c.get(PLATFORM, c)
    return ROOT / (c.get("binary") or c["file"])


def git_commit() -> str:
    if os.environ.get("HCE_COMMIT"):  # set on Modal, where there is no repository
        return os.environ["HCE_COMMIT"]
    try:
        sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True,
                             text=True, check=True).stdout.strip()
        dirty = subprocess.run(["git", "status", "--porcelain", "--", "src", "config", "scripts"],
                               cwd=ROOT, capture_output=True, text=True).stdout.strip()
        return sha + ("-dirty" if dirty else "")
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def stable_hash(obj) -> str:
    """Short hash of a JSON-serialisable object, or of config files by path."""
    blob = json.dumps(obj, sort_keys=True, default=str).encode()
    return hashlib.sha256(blob).hexdigest()[:12]


def config_hash(spec: dict) -> str:
    files = {name: (ROOT / "config" / name).read_text() for name in ("engines.toml", "costs.toml")}
    return stable_hash({"files": files, "spec": spec})


def provenance(spec: dict, seed: int, data_hash: str | None = None) -> dict:
    return {
        "commit": git_commit(),
        "config_hash": config_hash(spec),
        "data_hash": data_hash or engines_cfg()["book"]["sha256"][:12],
        "seed": seed,
    }
