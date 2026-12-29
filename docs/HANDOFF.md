# Handoff: Phase 3 measured, critical positions under way

State on 29 December 2026, branch `phase3/net`. No pull request is open for it; Tycho will ask for one.

- **Phase 2** is merged: [phase2-results.md](phase2-results.md).
- **Phase 3 (Objective 2)** is measured: [phase3-results.md](phase3-results.md). Tycho accepts the ["No" verdict](objective2-verdict.md) conditionally and wants a paper. [Criticisms and replies](objective2-criticisms.md) propose experiments A to D, whose schedule waits for Tycho.
- **Critical positions** come before Phase 4 ([ADR 0006](adr/0006-critical-positions-before-phase-4.md)). They are judged by Elo at equal total time ([ADR 0007](adr/0007-a-200-elo-threshold.md)), and by accuracy and time to calculate ([ADR 0008](adr/0008-accuracy-and-time-measures.md)).
  - [Match results](critical-results.md): on top of a sensible time plan, a perfect "your first thought is wrong" warning adds 61, 48 and 21 Elo at 2500, 2600 and 2700, and a perfect critical warning 43, 14 and 26. Nothing is playing now.
  - [Accuracy and time on real games](critical-accuracy.md): the target is now where a player is likely to go wrong. Checks a person could do reach 64% to 68% accuracy, and each loses Elo for Stockfish players once its own time is counted. Stockfish's gain from extra time must not be assumed to match a person's (Tycho, 28 December). No network reached 95% on critical positions: the largest, with 2.4 million numbers, gets 83%, and those a person could use 71% to 73%. Tycho decided on 29 December not to test Leela's networks: the evidence already shows this is far beyond a person. The findings are written up as [a paper](https://claude.ai/artifact/X3bw5bMbaeC7orkhonykas), with an [interactive page](interactive/index.html) beside it.
- **Phase 4 has not started.** It needs Tycho's go-ahead.

## Where things are

| What | Where |
| --- | --- |
| Datasets | `data/phase1/` and `data/phase2/` on the Mac, and the Modal volume `hce-data` |
| Real classical games with clock times | `data/broadcast/` on the Mac; `src/hce/habits.py` says how to rebuild it |
| Match logs | `results/raw/` on the Mac, and the Modal volume `hce-results` |
| Final weights | `weights/p2-add.json`, `weights/p2-add10.json`, `weights/p2-full.json` |
| PeSTO reference | `weights/pesto-mirrored.json` |
| Match jobs | `config/jobs/*.json` |

`p1-ceiling` holds games spoiled by the chess-library mix-up; use `p1-ceiling-2`. On the Modal volume, `p2-explore` holds games spoiled by crashing players; use `p2-explore-2`. `weights/p2-trial-*.json` are early versions, kept because the exploratory matches used them.

## Commands

```bash
.venv/bin/python -m hce.spending results
```

```bash
.venv/bin/python -I -m hce.accuracy
```

```bash
.venv/bin/python -m hce.spotter size
```

```bash
.venv/bin/python -m hce.phase2
```

```bash
.venv/bin/python -m hce.train linear weights/p2-add.json
```

```bash
.venv/bin/python -m hce.study material --pattern 3x3x2 --positions 20000 --settings '{"captures": "settle"}'
```

`python -m hce.serving JOBS.json` plays a jobs file on the Mac. `python -m hce.cloud play JOBS.json USD` deploys the committed code and plays it on Modal with a spending cap. Runs estimated above $10 need Tycho's agreement first, and spending stops at Tycho's $42.50 monthly limit. December's is nearly used, so Modal waits until 1 January.
