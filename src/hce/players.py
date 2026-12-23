"""Player definitions: how each kind of player is launched as a UCI engine.

A player is a plain dict so it can be hashed into the config hash. `fastchess_args`
turns one into the arguments of a fastchess `-engine` block.
"""

from __future__ import annotations

import sys

from .config import ROOT, VENV_BIN, engines_cfg, path

# Safety clock. No player's strength depends on time: Maia-3 and the hybrid
# player ignore the clock, and anchors are depth-limited. The clock only ends a
# game whose engine hangs (one Stockfish anchor once searched for hours), which
# then shows up as a time forfeit in the ledger instead of stalling the run.
NO_CLOCK = "3600+30"
# Anchors get a tighter safety clock so a hang forfeits well inside the
# supervisor's 45-minute stall limit. Their depth-limited searches take under a
# second, far below the ~8 s per move this allows, so it never limits strength.
# (Stockfish 19 at UCI_Elo 3100 has hung twice, both times as White in game 4
# of a chunk, searching for hours at 100% CPU.)
ANCHOR_CLOCK = "300+3"


def anchor_depth(elo: int) -> int:
    """Search depth at which Stockfish's UCI_Elo makes its weak pick.

    Stockfish maps UCI_Elo to a skill level (search.h, Skill) and picks its
    move when the iteration at depth 1 + int(level) completes; deeper search
    does not change the move. Limiting anchors to that depth gives the
    calibrated strength without any dependence on clock or machine speed.
    """
    e = (elo - 1320) / (3190 - 1320)
    level = min(19.0, max(0.0, ((37.2473 * e - 40.8525) * e + 22.2943) * e - 0.311438))
    return 1 + int(level)


def maia(elo: int, model: str | None = None) -> dict:
    m = engines_cfg()["maia3"]
    return {"kind": "maia", "elo": elo, "model": model or m["model"],
            "temperature": m["temperature"], "device": m["device"]}


def stockfish_elo(elo: int, tc: str | None = None) -> dict:
    """An anchor. With `tc` it plays on that clock instead of to a fixed depth,
    which is only for checking the anchors themselves."""
    return {"kind": "sf_elo", "elo": elo} | ({"tc": tc} if tc else {})


def stockfish_nodes(nodes: int) -> dict:
    """Full-strength Stockfish limited to a node count: deterministic (one thread,
    fresh process per game), unlike UCI_Elo anchors, whose weakened pick is
    randomised from the clock by design. The basis of the fixed-node ladder."""
    return {"kind": "sf_nodes", "nodes": nodes}


def hybrid(**params) -> dict:
    """The ceiling/hybrid player (src/hce/hybrid.py); params become its UCI options."""
    return {"kind": "hybrid", **params}


def ponderer(elo: int, trigger: str, threshold: float, trust: float, ahead: int = 3) -> dict:
    """Maia-3, looking `ahead` moves ahead on the moves the trigger picks."""
    return hybrid(elo=elo, k=3, trigger=trigger, threshold=threshold, decider="longer", ahead=ahead, trust=trust)


def thinker(nodes: int, trigger: str, threshold: float, longer: float) -> dict:
    """Stockfish at `nodes` a move, and `longer` times that on the moves the trigger picks."""
    return hybrid(nodes=nodes, trigger=trigger, threshold=threshold, decider="longer", longer=longer)


def turing() -> dict:
    """Turing's paper machine (src/hce/turing.py)."""
    return {"kind": "turing"}


def name(p: dict) -> str:
    if p["kind"] == "turing":
        return "turochamp"
    if p["kind"] == "maia":
        return f"maia{p['elo']}"
    if p["kind"] == "sf_elo":
        return f"sf{p['elo']}" + (f"-tc{p['tc']}" if p.get("tc") else "")
    if p["kind"] == "sf_nodes":
        return f"sfn{p['nodes']}"
    if p["kind"] == "hybrid":
        who = [f"sfn{p['nodes']}"] if p.get("nodes") else [f"maia{p['elo']}", f"k{p['k']}"]
        bits = [*who, p.get("trigger", "every")]
        if p.get("threshold") is not None and p.get("trigger") not in ("every", "rule"):
            bits.append(f"t{p['threshold']}")
        if p.get("forcing"):
            bits.append("forcing")
        # Anything else that is set gets into the name, so no two designs share one.
        rest = {k: v for k, v in p.items() if k not in ("kind", "elo", "k", "nodes", "trigger", "threshold", "forcing")
                and v is not None}
        decider = rest.pop("decider", "judge")
        if decider == "calc":
            bits += ["calc", str(rest.pop("evaluator", "material")).split("/")[-1].removesuffix(".json")]
        elif decider != "judge":
            bits.append(decider)
        if rest.get("positional"):
            bits.append("plus-" + str(rest.pop("positional")).split("/")[-1].removesuffix(".json"))
        bits += [f"{k}_{str(v).lower().replace('/', '.')}" for k, v in sorted(rest.items())]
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
                "option.Threads=1", "option.Hash=16",
                *([f"tc={p['tc']}"] if p.get("tc") else [f"tc={ANCHOR_CLOCK}", f"depth={anchor_depth(p['elo'])}"])]
    if p["kind"] == "sf_nodes":
        return ["-engine", f"cmd={path('stockfish')}", f"name={n}", "option.Threads=1",
                "option.Hash=16", f"tc={ANCHOR_CLOCK}", f"nodes={p['nodes']}"]
    if p["kind"] == "hybrid":
        def uci(v):
            return str(v).lower() if isinstance(v, bool) else str(v)
        opts = [f"option.{k}={uci(v)}" for k, v in sorted(p.items()) if k != "kind" and v is not None]
        return ["-engine", f"cmd={sys.executable}", f"name={n}",
                f"args=-m hce.hybrid --seed {seed}", f"dir={ROOT}", *opts, f"tc={NO_CLOCK}"]
    if p["kind"] == "turing":
        return ["-engine", f"cmd={sys.executable}", f"name={name(p)}", "args=-m hce.turing",
                f"dir={ROOT}", f"tc={NO_CLOCK}"]
    raise ValueError(p)
