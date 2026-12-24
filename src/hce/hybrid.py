"""The hybrid player as a UCI engine: intuition, trigger, and calculation.

On each move the intuition model (Maia-3, run as its own UCI program through the
AGPL wrapper in agpl/maia_policy) gives its candidates in policy order, with
their probabilities and value-head scores, and the move it would play. A critical-move trigger
decides whether to calculate. On a routine move the intuition model's own move is
played. On a critical move the `decider` option says who chooses between the
top-k candidates (plus forcing moves if enabled):

    judge   a deep Stockfish, the perfect judge that measures the ceiling
    first   the candidate that came to mind first: no calculation at all, the
            control that shows what the calculation itself adds
    calc    Max Calculation (hce.calc) with a memorised evaluator, its time
            divided by a time strategy (hce.timing) and charged to the cost
            ledger. When the game's hours run out, intuition plays on.
    longer  the same player thinks longer. Stockfish searches `longer` times as many
            positions. Maia-3 takes no thinking time, so it looks `ahead` moves ahead
            with its own knowledge (hce.lookahead) and draws from its odds times
            exp(V / `trust`): V is what looking ahead says of each candidate

A player above Maia-3's range is full-strength Stockfish limited to `nodes`
positions a move. Its strength-limited settings (UCI_Elo) can't think longer: they
pick a weakened move at a fixed depth, whatever the time.

The trigger is chosen by the `trigger` and `threshold` options; see
src/hce/triggers.py for the choices. With `record_labels` the judge also scores
every move, logging the gap between its best candidate and the intuition move as
a training label for triggers.

Each decision is appended as JSON to $HCE_MOVELOG_DIR/moves_<pid>.jsonl.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import random
import subprocess
import sys
import time
import tomllib
from typing import NamedTuple

import chess
import chess.engine

from . import players
from .calc import MaxCalculation, Settings, forcing as forcing_moves, pattern_seconds
from .config import ROOT, path
from .cost import Ledger, OutOfTime
from .evaluators import make_evaluator
from .serving import SharedMaia
from .timing import calc_cfg, choose_pattern, difficulty, make_strategy
from .triggers import Context, make_trigger

WARNING_NODES = 60_000  # as in hce.critical
WDL_SCALE = tomllib.loads((ROOT / "config/train.toml").read_text())["wdl_scale"]

EARLY = 12  # men on the board, below which a player with a time plan (`early`) speeds up

OPTIONS = {  # name: (type, default)
    "elo": ("spin", 1500), "k": ("spin", 3), "trigger": ("string", "every"),
    "threshold": ("string", "0.05"), "forcing": ("check", "false"),
    "judge_nodes": ("spin", 1_000_000), "record_labels": ("check", "false"),
    "favourite": ("string", "0"),  # below this chance of the likeliest move, play it unless critical
    "nodes": ("spin", 0), "longer": ("string", "8"), "glance": ("spin", 0), "early": ("spin", 1), "ahead": ("spin", 3), "trust": ("string", "0.02"),
    "decider": ("string", "judge"), "evaluator": ("string", "material"),
    "positional": ("string", "none"),  # weights that add one score per candidate: see hce.calc
    "plan_share": ("string", "1"),  # of a pattern's planned cost, what dropping lines usually leaves
    "strategy": ("string", "even"), "budget_hours": ("string", str(calc_cfg()["time"]["budget_hours"])),
    "expected_critical": ("string", str(calc_cfg()["time"]["expected_critical"])),
    "pattern": ("string", "auto"),  # or a fixed size, for tests of one size
    "patterns": ("string", "config"),  # sizes to choose from: config/calc.toml, or such as "2x2/2x3x2"
    "backup": ("string", "best"), "forcing_replies": ("check", "false"),
    "captures": ("string", "recaptures"),  # or settle, or none: see hce.calc
    "margin": ("string", "0"),
    "order": ("string", "none"),  # e.g. "20/60": see hce.calc.Settings
    "error_rate": ("string", "0"), "cost_scale": ("string", "1"),
}


class Candidate(NamedTuple):
    move: str      # UCI
    value: float   # Maia-3 value head: expected score for the mover after the move
    policy: float  # probability of the move under the intuition model


POLICY_WRAPPER = ROOT / "agpl" / "maia_policy" / "maia_policy_uci.py"


class MaiaClient:
    """Minimal UCI client for the Maia-3 policy wrapper (a separate AGPL program)."""

    def __init__(self, elo: int, seed: int):
        cmd = [sys.executable, str(POLICY_WRAPPER), *players.maia_command(players.maia(elo), seed)[1:]]
        # One thread per model: many games run side by side, and torch's default
        # of one thread per core oversubscribes the machine.
        env = dict(os.environ, OMP_NUM_THREADS="1", MKL_NUM_THREADS="1")
        self.p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL, text=True, bufsize=1, env=env)
        self._send("uci")
        self._wait("uciok")
        self._send("setoption name MultiPV value 5")
        self._send("isready")
        self._wait("readyok")

    def _send(self, line: str) -> None:
        self.p.stdin.write(line + "\n")
        self.p.stdin.flush()

    def _wait(self, token: str) -> list[str]:
        lines = []
        for line in self.p.stdout:
            lines.append(line.strip())
            if line.startswith(token):
                return lines
        raise RuntimeError("Maia-3 exited")

    def query(self, position_line: str) -> tuple[str, list[Candidate]]:
        """Returns (sampled move, candidates in policy order)."""
        self._send(position_line)
        self._send("go nodes 1")
        lines = self._wait("bestmove")
        values, policy = {}, {}
        for line in lines:
            if line.startswith("info string policy"):
                t = line.split()[3:]
                policy = {t[i]: float(t[i + 1]) for i in range(0, len(t), 2)}
            elif line.startswith("info") and " multipv " in line:
                t = line.split()
                w, d, l = (int(x) for x in t[t.index("wdl") + 1:t.index("wdl") + 4])
                values[t[t.index("pv") + 1]] = (w + 0.5 * d) / 1000
        cands = [Candidate(m, values.get(m, 0.5), p) for m, p in policy.items()]
        return lines[-1].split()[1], cands

    def close(self) -> None:
        try:
            self._send("quit")
            self.p.wait(timeout=5)
        except Exception:
            self.p.kill()


class Hybrid:
    def __init__(self, seed: int):
        self.seed = seed
        self.opts = {k: str(v[1]) for k, v in OPTIONS.items()}
        self.maia = None
        self.shared = False  # intuition from the batched server (hce.serving)
        self.judge = None
        self.player = None  # a Stockfish limited to `nodes`, instead of Maia-3
        self.warner = None  # finds critical positions, for the perfect warning
        self.board = chess.Board()
        self.position_line = "position startpos"
        self.calc = None
        logdir = os.environ.get("HCE_MOVELOG_DIR")
        self.log = open(os.path.join(logdir, f"moves_{os.getpid()}.jsonl"), "a") if logdir else None

    def ensure_started(self) -> None:
        if int(self.opts["nodes"]) and self.player is None:
            self.player = chess.engine.SimpleEngine.popen_uci(str(path("stockfish")), timeout=120)
            self.player.configure({"Threads": 1, "Hash": 16})  # as the fixed-node ladder's players
        if self.maia is None and self.player is None:
            shared, elo = os.environ.get("HCE_MAIA_SOCKET"), int(self.opts["elo"])
            warned = self.opts["trigger"] in ("critical", "surprise")
            self.shared = bool(shared) and (warned or self.opts["trigger"] in ("policy", "random") or (
                self.opts["decider"] in ("calc", "first", "longer") and self.opts["trigger"] in ("every", "rule")))
            self.maia = SharedMaia(shared, elo, self.seed) if self.shared else MaiaClient(elo, self.seed)
        if self.opts["decider"] == "calc" and self.calc is None:
            self.new_game()
        needs_judge = self.opts["decider"] == "judge" or self.opts["trigger"] == "oracle" \
            or self.opts["record_labels"] == "true"
        if self.warner is None and self.opts["trigger"] in ("critical", "surprise", "hidden", "unsettled"):
            self.warner = chess.engine.SimpleEngine.popen_uci(str(path("stockfish")), timeout=120)
            self.warner.configure({"Threads": 1, "Hash": 16})
        if self.judge is None and needs_judge:
            self.judge = chess.engine.SimpleEngine.popen_uci(str(path("stockfish")), timeout=120)
            self.judge.configure({"Threads": 1, "Hash": 64})

    def new_game(self) -> None:
        """Fresh time budget and time strategy; both last one game."""
        o = self.opts
        self.ev = make_evaluator(o["evaluator"])
        self.positional = None if o["positional"] == "none" else make_evaluator(o["positional"])
        scale = float(o["cost_scale"])
        self.patterns = {n: tuple(p) for n, p in calc_cfg()["patterns"].items()} if o["patterns"] == "config" \
            else {n: tuple(map(int, n.split("x"))) for n in o["patterns"].split("/")}
        self.planned = {n: float(o["plan_share"]) * pattern_seconds(p, self.ev, scale, o["captures"], self.positional) + Ledger(scale=scale).price_of("propose_candidates")
                        for n, p in self.patterns.items()}
        self.strategy = make_strategy(o["strategy"], float(o["budget_hours"]), float(o["expected_critical"]))
        self.calc = Ledger(limit=float(o["budget_hours"]) * 3600, scale=scale)

    def intuition(self) -> tuple[str, list[Candidate]]:
        """The intuition model on the game's position: (its move, candidates)."""
        if not self.shared:
            return self.maia.query(self.position_line)
        move, policy = self.maia.query(self.board)
        return move, [Candidate(m, None, p) for m, p in policy]

    def propose(self, line: list[chess.Move]) -> list[tuple[chess.Move, float]]:
        """The human's intuition after `line`: its likeliest moves."""
        if self.shared:
            board = self.board.copy()
            for m in line:
                board.push(m)
            return [(chess.Move.from_uci(m), p) for m, p in self.maia.query(board)[1]]
        sep = " " if " moves " in self.position_line else " moves "
        _, cands = self.maia.query(self.position_line + sep + " ".join(m.uci() for m in line))
        return [(chess.Move.from_uci(c.move), c.policy) for c in cands]

    def calculate(self, cands: list[Candidate], pool: list[chess.Move], sampled: chess.Move):
        """Max Calculation within the time strategy's allowance: (move, log fields)."""
        ledger, before = self.calc, self.calc.seconds
        hard = difficulty(cands[0].policy)
        allowance = self.strategy.allowance(ledger.limit - ledger.seconds, hard)
        size = self.opts["pattern"]
        if size == "auto":
            size = choose_pattern(allowance, self.planned)
        # The intuitive choice: the move the player would have made, if it is a candidate.
        # A player who weighs the order in which moves come to mind falls back on the first.
        intuitive = sampled if sampled in pool and self.opts["order"] == "none" else pool[0]
        info = {"difficulty": round(hard, 4), "allowance": round(allowance, 1), "pattern": size}
        if size is None:
            return intuitive, info
        settings = Settings(backup=self.opts["backup"], forcing_replies=self.opts["forcing_replies"] == "true",
                            captures=self.opts["captures"], margin=float(self.opts["margin"]),
                            error_rate=float(self.opts["error_rate"]), seed=self.seed,
                            order=() if self.opts["order"] == "none" else tuple(map(float, self.opts["order"].split("/"))))
        pattern = self.patterns[size]
        if self.opts["forcing"] == "true":  # extra candidates widen the first step
            pattern = (len(pool), *pattern[1:])
        calc = MaxCalculation(self.ev, self.propose, settings, ledger, self.positional)
        try:
            ledger.charge({"propose_candidates": 1})
            res = calc.run(self.board, pool, intuitive, pattern)
        except OutOfTime:
            return intuitive, info | {"finished": False}
        return res.move, info | {
            "calc_seconds": round(ledger.seconds - before, 1), "leaves": res.leaves, "finished": res.finished,
            "calc_scores": {m.uci(): round(v, 2) for m, v in res.scores.items()},
            "max_held": ledger.max_held, "max_visualised": ledger.max_visualised}

    def judge_scores(self, moves: list[chess.Move]) -> dict[chess.Move, float]:
        """Expected score (0 to 1) of each move, best first. The order comes from
        the raw scores, so moves whose expected scores round to the same value,
        as in won or lost positions, still rank correctly. Equal scores keep the
        order of `moves`."""
        nodes = int(self.opts["judge_nodes"])
        infos = self.judge.analyse(self.board, chess.engine.Limit(nodes=nodes),
                                   multipv=len(moves), root_moves=moves)
        scored = [(info["score"].pov(self.board.turn), info["pv"][0]) for info in infos if info.get("pv")]
        scored.sort(key=lambda x: moves.index(x[1]))
        scored.sort(key=lambda x: x[0], reverse=True)
        # Phase 0 used the sf12 model, so the oracle trigger's threshold refers to it.
        return {m: s.wdl(model="sf12", ply=self.board.ply()).expectation() for s, m in scored}

    def lead(self) -> float:
        """How far the best legal move is ahead of the second best, in expected score.
        Labelled as in hce.critical; a forced move is never critical."""
        if self.board.legal_moves.count() < 2:
            return 0.0
        infos = self.warner.analyse(self.board, chess.engine.Limit(nodes=WARNING_NODES), multipv=2, game=object())
        self.best = infos[0]["pv"][0]
        a, b = (max(-3000, min(3000, i["score"].pov(self.board.turn).score(mate_score=100_000))) for i in infos)
        return 1 / (1 + math.exp(-a / WDL_SCALE)) - 1 / (1 + math.exp(-b / WDL_SCALE))

    def misled(self) -> bool:
        """Whether the node-limited player's first thought isn't the best move: a search of
        `glance` nodes, or `longer` times shorter than usual. Call after `lead`."""
        return self.thought(int(self.opts["glance"]) or round(int(self.opts["nodes"]) / float(self.opts["longer"]))) != self.best

    def unsettled(self) -> bool:
        """Whether the node-limited player's choice changed in the second half of its usual thinking."""
        nodes = int(self.opts["nodes"])
        return self.thought(nodes) != self.thought(nodes // 2)

    def thought(self, nodes: int) -> chess.Move:
        """What the node-limited player would choose after `nodes`. The warner does the
        searching, so that the player gains nothing from it."""
        return self.warner.play(self.board, chess.engine.Limit(nodes=nodes), game=object()).move

    def looking_ahead(self, board: chess.Board, moves: int) -> float:
        """Expected score for the side to move, `moves` ahead along the player's three
        likeliest moves for each side, by the player's own judgement at the end."""
        if board.is_game_over():
            return 0.0 if board.is_checkmate() else 0.5
        policy, value = self.maia.query(board)[1], self.maia.value
        if not moves:
            return value
        return max(1 - self.after(board, chess.Move.from_uci(m), moves - 1) for m, _ in policy[:3])

    def after(self, board: chess.Board, move: chess.Move, moves: int) -> float:
        board.push(move)
        value = self.looking_ahead(board, moves)
        board.pop()
        return value

    def think_longer(self, cands: list[Candidate]) -> tuple[chess.Move, dict]:
        """Weighted choice between the candidates after looking ahead: (move, log fields)."""
        moves, board = [chess.Move.from_uci(c.move) for c in cands], self.board.copy()
        seen = [1 - self.after(board, m, int(self.opts["ahead"]) - 1) for m in moves]
        odds = [c.policy * math.exp((v - max(seen)) / float(self.opts["trust"])) for c, v in zip(cands, seen)]
        draw = random.Random(f"{self.seed} {self.board.fen()}").choices(moves, odds)[0]
        return draw, {"seen": [round(v, 4) for v in seen], "odds": [round(o / sum(odds), 4) for o in odds]}

    def choose_by_search(self) -> chess.Move:
        """A node-limited Stockfish that searches `longer` times as many positions when warned."""
        t0, nodes = time.time(), int(self.opts["nodes"])
        trigger = make_trigger(self.opts["trigger"], float(self.opts["threshold"]))
        critical = trigger.decide(Context(self.board, [], 0, [], None, None, self.lead, self.misled, self.unsettled)).critical
        if critical:
            nodes = round(nodes * float(self.opts["longer"]))
        if chess.popcount(self.board.occupied) >= EARLY:  # save time for the part of the game with more to calculate
            nodes *= int(self.opts["early"])
        move = self.player.play(self.board, chess.engine.Limit(nodes=nodes)).move
        if self.log:
            self.log.write(json.dumps({"fen": self.board.fen(), "ply": self.board.ply(), "trigger": trigger.name,
                                       "critical": critical, "nodes": nodes, "played": move.uci(),
                                       "secs": round(time.time() - t0, 3)}) + "\n")
            self.log.flush()
        return move

    def choose(self) -> chess.Move:
        if self.player:
            return self.choose_by_search()
        t0 = time.time()
        sampled_uci, cands = self.intuition()
        sampled = chess.Move.from_uci(sampled_uci)
        k = int(self.opts["k"])
        top = [chess.Move.from_uci(c.move) for c in cands[:k]]
        pool = list(dict.fromkeys(top))
        n_forcing = 0
        if self.opts["forcing"] == "true":
            extra = [m for m in forcing_moves(self.board) if m not in pool]
            n_forcing = len(extra)
            pool += extra
        trigger = make_trigger(self.opts["trigger"], float(self.opts["threshold"]))
        ctx = Context(self.board, cands, k, pool, sampled, self.judge_scores, self.lead)
        decision = trigger.decide(ctx)
        critical, scores = decision.critical, decision.scores or None
        if self.opts["record_labels"] == "true" and scores is None:
            scores = self.judge_scores(list(dict.fromkeys(pool + [sampled])))
        gap = None
        if scores and sampled in scores:
            gap = max(scores[m] for m in pool if m in scores) - scores[sampled]
        extra_log = {}
        # The move when not calculating: the player's own, or the likeliest if unsure.
        plain = pool[0] if cands[0].policy < float(self.opts["favourite"]) else sampled
        if self.calc is not None and self.opts["decider"] == "calc":
            try:
                self.calc.charge_seconds(decision.human_seconds)
            except OutOfTime:
                critical = False
            if critical and len(pool) > 1:
                move, extra_log = self.calculate(cands, pool, sampled)
            else:
                move = plain
            extra_log["game_seconds"] = round(self.calc.seconds, 1)
        elif critical and self.opts["decider"] == "longer":
            move, extra_log = self.think_longer(cands[:k])
        elif critical and self.opts["decider"] == "first":
            move = pool[0]
        elif critical and len(pool) > 1:
            if scores is None:
                scores = self.judge_scores(pool)
            move = next(m for m in scores if m in pool)  # best first
        else:
            move = plain
        if self.log:
            self.log.write(json.dumps({
                "fen": self.board.fen(), "ply": self.board.ply(), "trigger": trigger.name,
                "trigger_seconds": decision.human_seconds, "label_gap": gap,
                "critical": critical, "sampled": sampled_uci, "top": [m.uci() for m in top],
                "maia_values": [c.value and round(c.value, 3) for c in cands[:k]],
                "maia_policy": [round(c.policy, 4) for c in cands[:k]],
                "n_forcing": n_forcing, "played": move.uci(), "changed": move != sampled,
                **extra_log, "secs": round(time.time() - t0, 3)}) + "\n")
            self.log.flush()
        return move

    def run(self) -> None:
        for raw in sys.stdin:
            line = raw.strip()
            if not line:
                continue
            cmd = line.split()[0]
            if line == "uci":
                print("id name hce-hybrid")
                for name, (typ, default) in OPTIONS.items():
                    bounds = " min 0 max 1000000000" if typ == "spin" else ""
                    print(f"option name {name} type {typ} default {default}{bounds}")
                print("uciok", flush=True)
            elif cmd == "setoption":
                rest = line.split("name", 1)[1]
                name, _, value = rest.partition(" value ")
                self.opts[name.strip()] = value.strip()
            elif line == "isready":
                self.ensure_started()
                print("readyok", flush=True)
            elif line == "ucinewgame":
                self.board = chess.Board()
                self.calc = None
            elif cmd == "position":
                self.position_line = line
                t = line.split()
                if t[1] == "startpos":
                    board, i = chess.Board(), 2
                else:
                    board, i = chess.Board(" ".join(t[2:8])), 8
                if i < len(t) and t[i] == "moves":
                    for mv in t[i + 1:]:
                        board.push_uci(mv)
                self.board = board
            elif cmd == "go":
                self.ensure_started()
                print(f"bestmove {self.choose().uci()}", flush=True)
            elif line == "quit":
                break
        if self.maia:
            self.maia.close()
        for engine in (self.judge, self.warner, self.player):
            if engine:
                engine.quit()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=42)
    Hybrid(ap.parse_args().seed).run()


if __name__ == "__main__":
    main()
