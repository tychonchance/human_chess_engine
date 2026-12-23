"""Maia-3 move probabilities for a file of positions, in batches.

Copyright (C) 2026 Tycho Orton
This file imports Maia-3 (https://github.com/CSSLab/maia3, AGPL-3.0) and is
therefore licensed under the GNU Affero General Public License, version 3; see
LICENSE in this folder. The rest of the repository (MIT) talks to it only as a
separate program, through files.

    python maia_policy_batch.py IN.jsonl OUT.jsonl [--top 5] [--batch 256]
        [--workers 4] -- <maia3-uci arguments, e.g. --model maia3-79m --device cuda>

Each input line is {"fen": ..., "moves": [uci, ...], "elo": n}: the position is
the FEN after the moves, and the positions along the way are the history the
model sees (it uses the last eight). Each output line, in the same order, is
{"top": [[uci, probability], ...], "value": v}: the likeliest legal moves at
temperature 1, and the expected score for the side to move.
The probabilities are those of maia_policy_uci.py with --use-uci-history.
"""

import argparse
import json
import os
import sys

import chess
import torch
from torch.amp import autocast
from torch.utils.data import DataLoader, Dataset

from maia3.dataset import get_historical_tokens, get_legal_moves_mask, tokenize_board
from maia3.uci import Maia3UCIEngine, parse_args
from maia3.utils import mirror_move


class Positions(Dataset):
    def __init__(self, rows, cfg, all_moves_dict):
        self.rows, self.cfg, self.index = rows, cfg, all_moves_dict

    def __len__(self):
        return len(self.rows)

    def __getitem__(self, i):
        row = self.rows[i]
        board = chess.Board(row["fen"])
        history = [tokenize_board(board)]
        for m in row["moves"]:
            board.push_uci(m)
            history.append(tokenize_board(board))
        tokens = get_historical_tokens(history[-self.cfg.history:], self.cfg, base=0.0, inc=0.0,
                                       clk_left_before=0.0, clk_ponder=0.0)
        return tokens, get_legal_moves_mask(board, self.index), row["elo"], board.turn == chess.BLACK


def main():
    argv = sys.argv[1:]
    cut = argv.index("--")
    ap = argparse.ArgumentParser()
    ap.add_argument("input")
    ap.add_argument("output")
    ap.add_argument("--top", type=int, default=5)
    ap.add_argument("--batch", type=int, default=256)
    ap.add_argument("--workers", type=int, default=0)
    a = ap.parse_args(argv[:cut])
    cfg = parse_args(argv[cut + 1:])
    engine = Maia3UCIEngine(cfg)
    engine.ensure_model_loaded()
    with open(a.input) as f:
        rows = [json.loads(line) for line in f]
    loader = DataLoader(Positions(rows, cfg, engine.all_moves_dict), batch_size=a.batch,
                        num_workers=a.workers, pin_memory=cfg.device.startswith("cuda"))
    tmp = a.output + ".part"
    with open(tmp, "w") as out, torch.inference_mode():
        for tokens, mask, elo, black in loader:
            tokens, mask, elo = (x.to(cfg.device, non_blocking=True) for x in (tokens, mask, elo))
            with autocast("cuda", enabled=cfg.use_amp and cfg.device.startswith("cuda")):
                logits, value = engine.model(tokens, elo, elo)[:2]
            loss_draw_win = torch.softmax(value.float(), dim=-1)
            value = (loss_draw_win[:, 2] + loss_draw_win[:, 1] / 2).tolist()
            probs = torch.softmax(logits.float().masked_fill(~mask, float("-inf")), dim=-1)
            p, idx = torch.topk(probs, k=a.top, dim=-1)
            for ps, ids, flip, v in zip(p.tolist(), idx.tolist(), black.tolist(), value):
                top = []
                for q, j in zip(ps, ids):
                    if q > 0:  # fewer legal moves than `top`
                        uci = engine.idx_to_move[j]
                        top.append([mirror_move(uci) if flip else uci, round(q, 6)])
                out.write(json.dumps({"top": top, "value": round(v, 5)}) + "\n")
    os.replace(tmp, a.output)


if __name__ == "__main__":
    main()
