# Handoff: Phase 2 measured, waiting for review

State on 14 December 2026, branch `phase2/linear`.

- **Phase 2** is built and measured: [phase2-results.md](phase2-results.md). The rich linear evaluator fails its main criterion. Counting material over longer lines does better in the same time.
- **Phase 3 has not started.** It needs Tycho's go-ahead.
- **Decided on 14 December:** designs must beat the no-calculation control, and are compared at 5 hours a game ([ADR 0004](adr/0004-how-designs-are-compared.md)).
- No pull request is open.

## Where things are

| What | Where |
| --- | --- |
| Datasets | `data/phase1/` and `data/phase2/` on the Mac, and the Modal volume `hce-data` |
| Match logs | `results/raw/` on the Mac, and the Modal volume `hce-results` |
| Final weights | `weights/p2-add.json`, `weights/p2-add10.json`, `weights/p2-full.json` |
| PeSTO reference | `weights/pesto-mirrored.json` |
| Match jobs | `config/jobs/*.json` |

`p1-ceiling` holds games spoiled by the chess-library mix-up; use `p1-ceiling-2`. On the Modal volume, `p2-explore` holds games spoiled by crashing players; use `p2-explore-2`. `weights/p2-trial-*.json` are early versions, kept because the exploratory matches used them.

## Commands

```bash
.venv/bin/python -m hce.phase2
```

```bash
.venv/bin/python -m hce.train linear weights/p2-add.json
```

```bash
.venv/bin/python -m hce.study material --pattern 3x3x2 --positions 20000 --settings '{"captures": "settle"}'
```

`python -m hce.serving JOBS.json` plays a jobs file on the Mac. `python -m hce.cloud play JOBS.json USD` deploys the committed code and plays it on Modal with a spending cap. Runs estimated above $10 need Tycho's agreement first, and spending stops at $35 in any month.
