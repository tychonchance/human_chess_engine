"""One Maia-3 for many games: move probabilities over a local socket, in batches.

Copyright (C) 2026 Tycho Orton
This file imports Maia-3 (https://github.com/CSSLab/maia3, AGPL-3.0) and is
therefore licensed under the GNU Affero General Public License, version 3; see
LICENSE in this folder. The rest of the repository (MIT) talks to it only as a
separate program, over a socket.

    python maia_policy_server.py SOCKET [--batch 64] [--top 5] -- <maia3-uci arguments>

Each connection speaks UCI's position command and a go command that names the
level and the seed:

    position fen <fen> moves <uci> ...
    go elo 1500 seed 7
    info string value <expected score for the side to move>
    info string policy <move> <probability> ...    (likeliest first, temperature 1)
    bestmove <move>

The moves given are the history the model sees (it uses the last eight
positions). The probabilities are those of maia_policy_uci.py with
--use-uci-history. The sampled move depends only on the seed and the position, not
on what was asked before, so designs can be compared on the same luck.
Requests that arrive together are evaluated together.
"""

import argparse
import hashlib
import os
import selectors
import socket
import sys
from collections import OrderedDict, deque

import chess
import torch

from maia3.dataset import get_historical_tokens, get_legal_moves_mask, tokenize_board
from maia3.uci import Maia3UCIEngine, parse_args
from maia3.utils import mirror_move


def uniform(seed, fen):
    return int.from_bytes(hashlib.sha256(f"{seed} {fen}".encode()).digest()[:8], "big") / 2**64


class Request:
    def __init__(self, engine, tokens_of, position, elo, seed, reply):
        head, _, moves = (position + " ").partition(" moves ")
        fen = head.removeprefix("position ").removeprefix("fen ").strip()
        board = chess.Board() if fen == "startpos" else chess.Board(fen)
        history = deque([tokens_of(board)], maxlen=engine.cfg.history)
        for m in moves.split():
            board.push_uci(m)
            history.append(tokens_of(board))
        self.tokens = get_historical_tokens(history, engine.cfg, base=0.0, inc=0.0, clk_left_before=0.0,
                                            clk_ponder=0.0)
        self.mask = get_legal_moves_mask(board, engine.all_moves_dict)
        self.black, self.elo = board.turn == chess.BLACK, elo
        self.u = uniform(seed, board.fen())
        self.reply = reply


def token_cache(size=20000):
    """tokenize_board with a memory: successive requests of a game share most of
    their history."""
    seen = OrderedDict()

    def tokens_of(board):
        key = (board.turn, board.pawns, board.knights, board.bishops, board.rooks, board.queens, board.kings,
               board.occupied_co[0])
        if key not in seen:
            seen[key] = tokenize_board(board)
            if len(seen) > size:
                seen.popitem(last=False)
        return seen[key]
    return tokens_of


def evaluate(engine, todo, top):
    """Answer a batch of requests."""
    device = engine.cfg.device
    with torch.inference_mode():
        tokens = torch.stack([r.tokens for r in todo]).to(device)
        elo = torch.tensor([r.elo for r in todo], device=device)
        # Full precision, so that a position's probabilities do not depend on what
        # else is in its batch beyond about one part in ten million.
        logits, value = (x.float().cpu() for x in engine.model(tokens, elo, elo)[:2])
        loss_draw_win = torch.softmax(value.double(), dim=-1)
        value = loss_draw_win[:, 2] + loss_draw_win[:, 1] / 2
        mask = torch.stack([r.mask for r in todo])
        probs = torch.softmax(logits.masked_fill(~mask, float("-inf")).double(), dim=-1)
        best, idx = torch.topk(probs, k=top, dim=-1)
        total = probs.cumsum(-1)
        u = torch.tensor([[r.u] for r in todo], dtype=torch.double)
        drawn = torch.searchsorted(total, u * total[:, -1:], right=True)
    for r, ps, ids, d, v in zip(todo, best.tolist(), idx.tolist(), drawn[:, 0].tolist(), value.tolist()):
        def uci(j):
            return mirror_move(engine.idx_to_move[j]) if r.black else engine.idx_to_move[j]
        r.reply(f"info string value {v:.6f}\ninfo string policy " + " ".join(f"{uci(j)} {p:.6f}" for p, j in zip(ps, ids) if p > 0)
                + f"\nbestmove {uci(d)}\n")


def serve(engine, listener, batch, top):
    """One thread reads whatever has arrived, evaluates it as a batch, and answers."""
    sel = selectors.DefaultSelector()
    sel.register(listener, selectors.EVENT_READ)
    unread, position, todo = {}, {}, deque()
    tokens_of = token_cache()

    def replier(conn):
        def reply(text):
            if conn in unread:
                try:
                    conn.sendall(text.encode())
                except OSError:  # its game has ended
                    pass
        return reply

    while True:
        for key, _ in sel.select(0 if todo else None):
            conn = key.fileobj
            if conn is listener:
                conn, _ = listener.accept()
                sel.register(conn, selectors.EVENT_READ)
                unread[conn], position[conn] = b"", "position startpos"
                continue
            try:
                data = conn.recv(65536)
            except OSError:
                data = b""
            if not data:
                sel.unregister(conn)
                del unread[conn], position[conn]
                conn.close()
                continue
            *lines, unread[conn] = (unread[conn] + data).split(b"\n")
            for line in (x.decode().strip() for x in lines):
                if line.startswith("position"):
                    position[conn] = line
                elif line.startswith("go"):
                    t = line.split()
                    todo.append(Request(engine, tokens_of, position[conn], int(t[2]), t[4], replier(conn)))
        if todo:
            evaluate(engine, [todo.popleft() for _ in range(min(batch, len(todo)))], top)


def main():
    argv = sys.argv[1:]
    cut = argv.index("--")
    ap = argparse.ArgumentParser()
    ap.add_argument("socket")
    ap.add_argument("--batch", type=int, default=64)
    ap.add_argument("--top", type=int, default=5)
    a = ap.parse_args(argv[:cut])
    engine = Maia3UCIEngine(parse_args(argv[cut + 1:]))
    engine.ensure_model_loaded()
    if os.path.exists(a.socket):
        os.unlink(a.socket)
    with socket.socket(socket.AF_UNIX) as listener:
        listener.bind(a.socket)
        listener.listen(512)
        print("ready", flush=True)
        serve(engine, listener, a.batch, a.top)


if __name__ == "__main__":
    main()
