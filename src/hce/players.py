"""Player definitions: how each kind of player is launched as a UCI engine.

A player is a plain dict so it can be hashed into the config hash. `fastchess_args`
turns one into the arguments of a fastchess `-engine` block.
"""

from __future__ import annotations

import sys

from .config import ROOT, VENV_BIN, engines_cfg, path

# Clock for engines that ignore time (Maia-3, the hybrid player): long enough
# that they never lose on time. Stockfish anchors get a real clock; their
# strength is set by the skill level's fixed search depth, not by the clock.
NO_CLOCK = "36000+0"
ANCHOR_TC = "10+0.1"


def maia(elo: int, model: str | None = None) -> dict:
    m = engines_cfg()["maia3"]
    return {"kind": "maia", "elo": elo, "model": model or m["model"],
            "temperature": m["temperature"], "device": m["device"]}


def stockfish_elo(elo: int) -> dict:
    return {"kind": "sf_elo", "elo": elo}


def hybrid(**params) -> dict:
    """The ceiling/hybrid player (src/hce/hybrid.py); params become its UCI options."""
    return {"kind": "hybrid", **params}


def name(p: dict) -> str:
    if p["kind"] == "maia":
        return f"maia{p['elo']}"
    if p["kind"] == "sf_elo":
        return f"sf{p['elo']}"
    if p["kind"] == "hybrid":
        bits = [f"maia{p['elo']}", f"k{p['k']}", p.get("trigger", "every")]
        if p.get("threshold") is not None and p.get("trigger") not in ("every", "rule"):
            bits.append(f"t{p['threshold']}")
        if p.get("forcing"):
            bits.append("forcing")
        return "hyb-" + "-".join(bits)
    raise ValueError(p)


def maia_command(p: dict, seed: int) -> list[str]:
    cmd = [str(VENV_BIN / "maia3-uci"), "--model", p["model"], "--use-uci-history",
           "--local-files-only", "--elo", str(p["elo"]), "--temperature", str(p["temperature"]),
           "--device", p["device"], "--seed", str(seed)]
    if p["device"] == "cpu":
        cmd.append("--no-use-amp")
    return cmd


def fastchess_args(p: dict, seed: int) -> list[str]:
    n = name(p)
    if p["kind"] == "maia":
        cmd = maia_command(p, seed)
        return ["-engine", f"cmd={cmd[0]}", f"name={n}", "args=" + " ".join(cmd[1:]),
                f"tc={NO_CLOCK}"]
    if p["kind"] == "sf_elo":
        return ["-engine", f"cmd={path('stockfish')}", f"name={n}",
                "option.UCI_LimitStrength=true", f"option.UCI_Elo={p['elo']}",
                "option.Threads=1", "option.Hash=16", f"tc={ANCHOR_TC}"]
    if p["kind"] == "hybrid":
        def uci(v):
            return str(v).lower() if isinstance(v, bool) else str(v)
        opts = [f"option.{k}={uci(v)}" for k, v in sorted(p.items()) if k != "kind" and v is not None]
        return ["-engine", f"cmd={sys.executable}", f"name={n}",
                f"args=-m hce.hybrid --seed {seed}", f"dir={ROOT}", *opts, f"tc={NO_CLOCK}"]
    raise ValueError(p)
