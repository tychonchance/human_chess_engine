"""The hybrid player as a UCI engine, here with a perfect judge (Phase 0 ceiling).

On each move the intuition model (Maia-3, run as its own UCI program through the
AGPL wrapper in agpl/maia_policy) gives its candidates in policy order, with
their probabilities and value-head scores, and the move it would play. A critical-move trigger
decides whether to calculate. On a routine move the intuition model's own move is
played. On a critical move a deep Stockfish chooses the best of the top-k
candidates (plus forcing moves if enabled).

Triggers:
  every      every move is critical: the absolute ceiling.
  oracle     critical when the judge's best candidate beats the intuition move by
             more than `threshold` in expected score (0-1). Knows the answer, so
             it is a ceiling for triggers, not something a human can do.
  rule       a board rule from the manual (see rule_trigger), charged every move.
  policy     the human's own sense of difficulty, at no cost: critical when the
             intuition model's most likely move has probability below `threshold`.
  maiavalue  an alternative sense: critical when Maia-3's value head spreads its
             top-k candidates by more than `threshold` in expected score.

Each decision is appended as JSON to $HCE_MOVELOG_DIR/moves_<pid>.jsonl.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from typing import NamedTuple

import chess
import chess.engine

from . import players
from .config import ROOT, path

OPTIONS = {  # name: (type, default)
    "elo": ("spin", 1500), "k": ("spin", 3), "trigger": ("string", "every"),
    "threshold": ("string", "0.05"), "forcing": ("check", "false"),
    "judge_nodes": ("spin", 1_000_000),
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


def forcing_moves(board: chess.Board) -> list[chess.Move]:
    """Checks, captures and promotions: what a human lists in under 30 s."""
    return [m for m in board.legal_moves
            if board.is_capture(m) or board.gives_check(m) or m.promotion]


VALUE = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9, chess.KING: 100}


def _under_threat(board: chess.Board, sq: int) -> bool:
    """Piece on sq is attacked by a cheaper piece, or attacked and undefended."""
    piece = board.piece_at(sq)
    attackers = board.attackers(not piece.color, sq)
    if not attackers:
        return False
    if not board.attackers(piece.color, sq):
        return True
    return min(VALUE[board.piece_type_at(a)] for a in attackers) < VALUE[piece.piece_type]


def rule_trigger(board: chess.Board) -> bool:
    """The manual's critical-move rule, checkable at a glance:
    1. I am in check, or the opponent's last move was a capture;
    2. one of my pieces is attacked by a cheaper piece, or attacked and undefended;
    3. I can capture an undefended piece, or a piece worth at least the capturer;
    4. three or more enemy pieces bear on my king's zone.
    """
    if board.is_check():
        return True
    if board.move_stack:
        last = board.pop()
        was_capture = board.is_capture(last)
        board.push(last)
        if was_capture:
            return True
    us = board.turn
    for sq in board.pieces(chess.PAWN, us) | board.pieces(chess.KNIGHT, us) | board.pieces(chess.BISHOP, us) \
            | board.pieces(chess.ROOK, us) | board.pieces(chess.QUEEN, us):
        if _under_threat(board, sq):
            return True
    for m in board.legal_moves:
        if board.is_capture(m) and not board.is_en_passant(m):
            victim = board.piece_type_at(m.to_square)
            if VALUE[victim] >= VALUE[board.piece_type_at(m.from_square)] or not board.attackers(not us, m.to_square):
                return True
    king = board.king(us)
    zone = chess.SquareSet(chess.BB_KING_ATTACKS[king]) | chess.SquareSet.from_square(king)
    attackers = set()
    for sq in zone:
        attackers |= set(board.attackers(not us, sq))
    return len(attackers) >= 3


class Hybrid:
    def __init__(self, seed: int):
        self.seed = seed
        self.opts = {k: str(v[1]) for k, v in OPTIONS.items()}
        self.maia = None
        self.judge = None
        self.board = chess.Board()
        self.position_line = "position startpos"
        logdir = os.environ.get("HCE_MOVELOG_DIR")
        self.log = open(os.path.join(logdir, f"moves_{os.getpid()}.jsonl"), "a") if logdir else None

    def ensure_started(self) -> None:
        if self.maia is None:
            self.maia = MaiaClient(int(self.opts["elo"]), self.seed)
        if self.judge is None:
            self.judge = chess.engine.SimpleEngine.popen_uci(str(path("stockfish")))
            self.judge.configure({"Threads": 1, "Hash": 64})

    def judge_scores(self, moves: list[chess.Move]) -> dict[chess.Move, float]:
        nodes = int(self.opts["judge_nodes"])
        infos = self.judge.analyse(self.board, chess.engine.Limit(nodes=nodes),
                                   multipv=len(moves), root_moves=moves)
        out = {}
        for info in infos:
            if "pv" in info and info["pv"]:
                s = info["score"].pov(self.board.turn)
                out[info["pv"][0]] = s.wdl(model="sf", ply=self.board.ply()).expectation()
        return out

    def choose(self) -> chess.Move:
        t0 = time.time()
        sampled_uci, cands = self.maia.query(self.position_line)
        sampled = chess.Move.from_uci(sampled_uci)
        k = int(self.opts["k"])
        top = [chess.Move.from_uci(c.move) for c in cands[:k]]
        pool = list(dict.fromkeys(top))
        n_forcing = 0
        if self.opts["forcing"] == "true":
            extra = [m for m in forcing_moves(self.board) if m not in pool]
            n_forcing = len(extra)
            pool += extra
        trigger = self.opts["trigger"]
        threshold = float(self.opts["threshold"])
        scores = None
        if trigger == "every":
            critical = True
        elif trigger == "rule":
            critical = rule_trigger(self.board)
        elif trigger == "policy":
            critical = cands[0].policy < threshold
        elif trigger == "maiavalue":
            vals = [c.value for c in cands[:k]]
            critical = len(vals) > 1 and max(vals) - min(vals) > threshold
        elif trigger == "oracle":
            scores = self.judge_scores(list(dict.fromkeys(pool + [sampled])))
            critical = max(scores[m] for m in pool if m in scores) - scores.get(sampled, 0.0) > threshold
        else:
            raise ValueError(trigger)
        if critical and len(pool) > 1:
            if scores is None:
                scores = self.judge_scores(pool)
            move = max((m for m in pool if m in scores), key=lambda m: scores[m])
        else:
            move = sampled
        if self.log:
            self.log.write(json.dumps({
                "fen": self.board.fen(), "ply": self.board.ply(), "trigger": trigger,
                "critical": critical, "sampled": sampled_uci, "top": [m.uci() for m in top],
                "maia_values": [round(c.value, 3) for c in cands[:k]],
                "maia_policy": [round(c.policy, 4) for c in cands[:k]],
                "n_forcing": n_forcing, "played": move.uci(), "changed": move != sampled,
                "secs": round(time.time() - t0, 3)}) + "\n")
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
        if self.judge:
            self.judge.quit()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=42)
    Hybrid(ap.parse_args().seed).run()


if __name__ == "__main__":
    main()
