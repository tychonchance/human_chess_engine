"""Keep a long run alive: restart after crashes and stalls, and record both.

    python -m hce.supervise phase0 run      # supervise `python -m hce.phase0 run`

The child runs in its own process group so a stalled run can be killed with all
its engines. Progress means a new row in the run's ledger. Writes, under
results/raw/<run>/:
  status.json   heartbeat every minute: state, restarts, ledger rows, last progress
  crashes.log   one block per crash or stall: time, cause, tail of runner.log

Gives up after MAX_FAILURES consecutive failures with no progress between them,
since then the fault needs a code fix rather than a restart.
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time
from datetime import datetime, timezone

from .config import RAW, ROOT
from .io import atomic_write_text

STALL_SECONDS = 45 * 60
MAX_FAILURES = 4
POLL = 60


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def main() -> None:
    module, args = sys.argv[1], sys.argv[2:]
    run_dir = RAW / module
    run_dir.mkdir(parents=True, exist_ok=True)
    ledger, log = run_dir / "ledger.jsonl", run_dir / "runner.log"
    status_file, crashes = run_dir / "status.json", run_dir / "crashes.log"

    def rows() -> int:
        return sum(1 for _ in ledger.open()) if ledger.exists() else 0

    restarts = failures = 0
    while True:
        for part in run_dir.glob("*/*.part"):
            part.unlink()
        with log.open("a") as f:
            f.write(f"\n=== supervisor start {now()} ===\n")
            child = subprocess.Popen([sys.executable, "-m", f"hce.{module}", *args], cwd=ROOT,
                                     stdout=f, stderr=subprocess.STDOUT, start_new_session=True)
        last_rows, last_progress = rows(), time.time()
        cause = None
        while True:
            time.sleep(POLL)
            n = rows()
            if n > last_rows:
                last_rows, last_progress, failures = n, time.time(), 0
            code = child.poll()
            if code is not None:
                cause = None if code == 0 else f"exit code {code}"
                break
            if time.time() - last_progress > STALL_SECONDS:
                cause = f"stall: no ledger row for {STALL_SECONDS // 60} min"
                os.killpg(child.pid, signal.SIGKILL)
                child.wait()
                break
            atomic_write_text(status_file, json.dumps({
                "state": "running", "pid": child.pid, "restarts": restarts, "ledger_rows": n,
                "last_progress": datetime.fromtimestamp(last_progress, timezone.utc).isoformat(timespec="seconds"),
                "updated": now()}))
        if cause is None:
            atomic_write_text(status_file, json.dumps({"state": "done", "restarts": restarts,
                                               "ledger_rows": rows(), "updated": now()}))
            return
        tail = log.read_text().splitlines()[-40:]
        with crashes.open("a") as f:
            f.write(f"--- {now()} {cause} (restart {restarts + 1})\n" + "\n".join(tail) + "\n")
        # Leftover engines from a crashed child would compete for the CPU.
        try:
            os.killpg(child.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        failures += 1
        restarts += 1
        if failures >= MAX_FAILURES:
            atomic_write_text(status_file, json.dumps({"state": "gave_up", "restarts": restarts,
                                               "cause": cause, "updated": now()}))
            return
        time.sleep(60)


if __name__ == "__main__":
    main()
