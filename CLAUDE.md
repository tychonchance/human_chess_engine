# Human Chess Engine

A research codebase with two goals: find the strongest chess algorithm an exceptionally capable human can carry out without electronic help, and test whether Max Deutsch's 2017 "Max Chess" idea would have worked with more time. The full plan, with phases and acceptance criteria, is in [docs/PLAN.md](docs/PLAN.md). Read it before starting a phase.

## Objectives

1. **Strongest human-executable algorithm.** A 1500-rated player with world-class memory and mental arithmetic proposes 2–3 candidate moves by intuition. A memorised algorithm chooses between them on critical moves. Find the design that adds the most Elo per hour of calculation, and export it as a manual a person can learn.
2. **Deutsch's idea.** Reproduce his 773→16→16→1 network and his Max Chess loop faithfully, then give it more data, training, memorisation and calculation time. Measure whether it reaches Carlsen's level, or where it stops improving.

## Settled decisions

Change these only with an ADR in `docs/adr/` and Tycho's agreement.

- **Simulated human.** Maia-3 (CSSLab/maia3), used as published with no tuning, stands in for the human. Main runs use 1500; 2200 and 2600 test Deutsch's conjecture; 1100 is used only for the faithful reproduction. Exact Elo of the intuition model does not matter.
- **The algorithm never generates moves from scratch.** It judges the player's candidates. Forcing moves (checks, captures, threats) may be added only if a human can list them in 30 s or less.
- **Critical-move trigger.** Three versions are compared: an oracle (ceiling studies only), the human's own sense (simulated by the intuition model's uncertainty, at no cost), and a rule from the manual, charged on every move and capped at 30 s.
- **The metric is Elo gained over the intuition model playing alone, against human-hours of calculation per game.** Every design is also reported against the no-calculation control, and is called useful only if it beats it (ADR 0004). Strength claims come from matches, never from training loss.
- **Ratings** use Stockfish's `UCI_LimitStrength`/`UCI_Elo` players as anchors. The gaps between anchors are measured in our own matches, and only the 2900 level is held at its label (ADRs 0001 and 0003). There is a fast fixed-node ladder calibrated against them once. Report 95% intervals; use SPRT for yes/no decisions.
- **Competitive play means FIDE-rated play**, which allows no notes or analysis board. The final algorithm must run entirely in the head; pen and paper are only an intermediate trial.
- **Objective 2 stops** when the hybrid player reaches 2900 (success), or at the approach's limit: the last three architecture ideas each add under 10 Elo (SPRT) and doubling data or training time moves held-out loss by under 1%. "Consistent with his approach" means a learned evaluator over the board, executed by hand, scoring the positions the candidates lead to. Looking at replies is reported separately as an extension.

## Cost model

Every design reports four ledgers. Keep them separate, because the brief asks to distinguish memorisation from arithmetic and bookkeeping.

- **Execution:** minutes per critical move and hours per game. Charge the score change a move causes, not a full evaluation, wherever the design allows it.
- **Memorisation:** values to memorise, total digits, and how regular the tables are.
- **Error sensitivity:** Elo lost when human arithmetic errors are injected.
- **Mental load:** the most numbers held at once, and moves visualised without a board.

All cost constants live in one config file. The defaults are Deutsch's: 3 s per arithmetic operation and 1 s per memory recall; the rest are guesses listed in the plan. Until human trials calibrate them, every headline number also reports the result with each constant at ±50%. Search budgets are enforced from the cost ledger, never from wall-clock time, so results do not depend on the machine.

## Gates

Phase gates are Tycho's decisions. At each gate, present the evidence and stop; do not start the next phase unprompted.

- **Gate 0:** the ceiling when a perfect judge picks among the top 2 or 3 candidates at each rating, compared with 2900. It decides whether better judging or better candidates matter more.
- **Gate 4:** the lead architecture.
- **Gate 5:** proof of concept, required before recruiting volunteers. In simulation, the lead design adds at least 300 Elo to the 1500 player within 5 hours of calculation per game, and still adds a significant gain with every cost constant at +50%.

## Environment

- **Machine:** Tycho's MacBook Air (M2, 16 GB). It is fanless, so long all-core runs throttle. Make long jobs resumable (append results per game, skip finished work on restart) and run them overnight.
- **Stack:** Python 3.12 in a virtual environment at `.venv` (built by `scripts/setup.sh` with uv from the pinned `requirements.lock`; never install into the system Python), python-chess, PyTorch (MPS where it helps), NumPy. A pinned Stockfish release, Maia-3 through its UCI engine, fastchess or cutechess-cli for matches, Ordo for ratings. Add a compiled hot loop (Numba or Rust) only if match throughput falls short.
- **Cloud:** Modal, from Phase 1 (ADR 0002), within Tycho's spending limit of $42.50 a month, free credit included. Estimate the cost of each large run first. Never read, print or commit `~/.modal.toml`.

## Data

- **fishtest_pgns** (Hugging Face `official-stockfish/fishtest_pgns`) is about 1 TB. Never clone it whole: download selected dates with `huggingface_hub.snapshot_download(allow_patterns=...)`. Each move carries a comment such as `{-0.91/21 1.749s}`. Drop mate scores from games before 2025, which the dataset flags as unreliable. Some castling moves between 2024-08-05 and 2025-02-24 lack their `+`/`#` suffix, so the parser must tolerate them.
- **Lichess open database** monthly files are large. Stream and filter them by rating rather than storing them whole. These are the main source of positions, because they are the positions players at each rating actually reach.
- **Splits are by game**, with deduplication by position hash, so no game appears in two splits.

## Reproducibility

- Every result row records the commit, config hash, data hash and seed.
- Every results table must regenerate from raw logs.
- Never commit data, model weights, engine binaries or raw match logs (see `.gitignore`).

## Licensing

This repository is MIT-licensed. Stockfish (GPL-3.0) and Maia-3 (AGPL-3.0) are run as separate programs over UCI. Do not copy or modify their source in this repository. The one exception is `agpl/`: code there imports Maia-3, is licensed AGPL-3.0, and is still used by the MIT code only as a separate program over UCI (agreed by Tycho, 6 December 2026). Keep MIT code from importing anything in `agpl/`.

## Working conventions

- **Domain language** lives in `GLOSSARY.md`, and hard-to-reverse decisions in `docs/adr/`. The domain-modeling skill creates both when they are first needed.
- **Stress-testing a plan:** run `/grill-with-docs` before building anything non-trivial.
- **Spelling:** British English in docs and comments.
