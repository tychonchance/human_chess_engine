"""Crash-safe file helpers.

Rules every long job follows, so it can be killed at any instant and re-run:
  * a result file appears only when complete: write to a temporary name in the
    same folder, flush to disk, then rename (atomic on one filesystem);
  * append-only logs are written one whole line per write, and readers skip a
    final line left incomplete by a crash;
  * work is skipped on restart only if its completed file exists.
"""

from __future__ import annotations

import json
import os
from pathlib import Path


def atomic_write_text(path: Path, text: str) -> None:
    path = Path(path)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    with tmp.open("w") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def append_jsonl(path: Path, row: dict) -> None:
    line = json.dumps(row) + "\n"
    with Path(path).open("a") as f:
        f.write(line)
        f.flush()
        os.fsync(f.fileno())


def read_jsonl(path: Path) -> list[dict]:
    """Rows of a JSONL file, ignoring a final line cut short by a crash."""
    path = Path(path)
    if not path.exists():
        return []
    rows = []
    for line in path.read_text().splitlines():
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return rows
