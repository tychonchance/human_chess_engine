"""Maia-3 as a UCI engine that also reports its move probabilities.

Copyright (C) 2026 Tycho Orton
This file imports Maia-3 (https://github.com/CSSLab/maia3, AGPL-3.0) and is
therefore licensed under the GNU Affero General Public License, version 3; see
LICENSE in this folder. The rest of the repository (MIT) talks to it only as a
separate program over UCI.

Behaviour is identical to `maia3-uci` (same arguments, same sampled move for the
same seed) except that, before `bestmove`, it prints one extra line:

    info string policy <move> <probability> <move> <probability> ...

listing the MultiPV moves in policy order with their probabilities under the
model (temperature 1), so a caller can measure the model's uncertainty.
"""

import sys

from maia3.uci import Maia3UCIEngine, parse_args
from maia3.utils import seed_everything


class PolicyEngine(Maia3UCIEngine):

    def cmd_go(self, line):
        # Mirrors Maia3UCIEngine.cmd_go, adding the policy line. score_moves is
        # called once, so the sampled move matches the published engine's.
        self.ensure_model_loaded()
        move, top_moves = self.score_moves()
        for rank, item in enumerate(top_moves, start=1):
            win, draw, loss = item["wdl"]
            print(
                f"info depth 1 multipv {rank} score cp {win - loss} wdl {win} {draw} {loss} "
                f"pv {item['move'].uci()}",
                flush=True,
            )
        print("info string policy " + " ".join(f"{item['move'].uci()} {item['policy']:.6f}"
                                                 for item in top_moves), flush=True)
        if "infinite" in line.split():
            self.pending_bestmove = move
            self.pending_search = True
            return
        self.print_bestmove(move)


def main(argv=None):
    cfg = parse_args(argv)
    seed_everything(cfg.seed)
    PolicyEngine(cfg).run()


if __name__ == "__main__":
    main(sys.argv[1:])
