"""Download the pinned engines, tools and opening book into engines/.

Each download is checked against the SHA-256 in config/engines.toml. Work that
is already done is skipped, so re-running is cheap. `--no-ordo` leaves out Ordo,
which only cross-checks ratings and is built from source for macOS.
"""

from __future__ import annotations

import hashlib
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
import tomllib
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENGINES = ROOT / "engines"


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def download(url: str, expected: str, dest: Path) -> Path:
    if dest.exists() and sha256(dest) == expected:
        return dest
    print(f"downloading {url}", flush=True)
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    with urllib.request.urlopen(url) as r, tmp.open("wb") as f:
        shutil.copyfileobj(r, f)
    got = sha256(tmp)
    if got != expected:
        tmp.unlink()
        sys.exit(f"checksum mismatch for {url}: expected {expected}, got {got}")
    tmp.rename(dest)
    return dest


def extract(archive: Path, into: Path) -> None:
    into.mkdir(parents=True, exist_ok=True)
    if archive.suffix == ".zip":
        with zipfile.ZipFile(archive) as z:
            z.extractall(into)
    else:
        with tarfile.open(archive) as t:
            t.extractall(into, filter="data")


def main() -> None:
    cfg = tomllib.loads((ROOT / "config/engines.toml").read_text())
    cache = ENGINES / "downloads"

    for name in ("stockfish", "fastchess"):
        c = cfg[name][f"{platform.system().lower()}-{platform.machine()}"]
        binary = ROOT / c["binary"]
        if not binary.exists():
            archive = download(c["url"], c["sha256"], cache / Path(c["url"]).name)
            extract(archive, ENGINES)
        binary.chmod(0o755)
        print(f"{name}: {binary.relative_to(ROOT)}")

    c = cfg["ordo"]
    binary = ROOT / c["binary"]
    if not binary.exists() and "--no-ordo" not in sys.argv:
        archive = download(c["url"], c["sha256"], cache / "ordo.tar.gz")
        with tempfile.TemporaryDirectory() as tmp:
            extract(archive, Path(tmp))
            src = next(Path(tmp).glob("Ordo-*"))
            subprocess.run(
                ["make", "CFLAGS=-O2 -DNDEBUG -DMY_SEMAPHORES -DNSPINLOCKS -I myopt -I sysport"],
                cwd=src, check=True, stdout=subprocess.DEVNULL,
            )
            binary.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src / "ordo", binary)
    print(f"ordo: {binary.relative_to(ROOT)}")

    c = cfg["book"]
    book = ROOT / c["file"]
    if not book.exists():
        archive = download(c["url"], c["sha256"], cache / Path(c["url"]).name)
        extract(archive, book.parent)
    print(f"book: {book.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
