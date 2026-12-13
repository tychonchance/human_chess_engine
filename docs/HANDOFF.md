# Handoff note: 13 December 2026

Phase 1 is about a third built, on the branch `phase1/engine`. Nothing is running on the Mac or on Modal, and nothing is waiting on Tycho. The next job is the match runner for Modal.

## Where things stand

Phase 0 is finished and Gate 0 is approved ([results](phase0-results.md)). ADRs 0001 (ratings) and 0002 (Modal) are accepted. The Phase 1 design was agreed on 13 December; the decisions are in the table at the start of Phase 1 in [PLAN.md](PLAN.md).

| Phase 1 part | State |
| --- | --- |
| Critical-move triggers (`triggers.py`) | Built and tested |
| Crash-safe match runner on the Mac (`matches.py`, `io.py`) | Built and tested, with one gap described below |
| Evaluator interface (`evaluators.py`) | Built. Incremental scores matched full recomputation in 1 million random sequences, with no mismatches |
| Max Calculation and cost ledger (`calc.py`, `cost.py`) | Built, unit tests pass, plays full games |
| Time strategies: even, adaptive, few-deep (`timing.py`) | Built, unit tests pass. Only adaptive has been tried in games |
| Match runner on Modal | Not started. Modal is installed, connected and tested with one tiny job |
| Data: 1 million Lichess and 10 million fishtest positions | Not started |
| Training code and manual exporter | Not started |
| Benchmarks: fixed-node ladder, SPRT, known-gap check | Not started, apart from the fixed-node players |

No evaluator has been trained yet. Max Calculation currently runs with plain piece values, so its results so far say nothing about playing strength.

## Two things to know

1. **Repeatability is only partly shown.** The same six games were played twice to check that moves and costs repeat. The Mac went to sleep during the second run, and five of the six games ended early on the safety clock. All 48 of the hybrid player's moves in the second run matched the first, in both move and cost, but the check needs a full run before its box in the plan is ticked.
2. **Sleep can spoil a batch.** Sleep makes the safety clock run out, and the runner still saves the batch. Ratings ignore those games, so they are lost rather than wrong. The runner should replay such a batch instead.

## Next steps, in order

1. Make the runner reject and replay a batch that has time forfeits.
2. Build the Modal match runner, with all Modal code in one module. It needs Linux builds of Stockfish and fastchess pinned in `config/engines.toml`, which lists only the Mac ones.
3. Repeat the repeatability check, then rerun one Phase 0 ceiling (1500, top 3, every move: 2909) to show that the new code reproduces it.
4. Time a small labelling sample to get a real cost for the 1 million positions. The current figure of about $10 is a guess.
5. Build the data pipeline, the training code, the exporter and the benchmarks.
6. Show Tycho the Phase 1 results and stop. Phase 2 needs a go-ahead.

## Limits agreed with Tycho

- Modal runs estimated at $10 or less can start without asking. Ask first above that, and stop at $35 in any month; the account limit is $42.50. Spent so far: one test job, estimated at well under a cent.
- Never read, print, copy or commit `~/.modal.toml`.
- Phase 1 commits may be pushed to `phase1/engine`. No pull request has been opened or asked for.

## Picking it up

Run these from the repository folder. The first rebuilds the environment if needed, the second runs the tests in about a second, and the third repeats the million-sequence check in a few minutes.

```bash
scripts/setup.sh
```

```bash
.venv/bin/python -m pytest -q
```

```bash
.venv/bin/python -m hce.check_incremental
```

Pattern sizes and time-strategy settings are in `config/calc.toml`; human time costs are in `config/costs.toml`. Match logs are in `results/raw/` on the Mac only and are not in GitHub.
