# Handoff: Phase 3 measured, verdict waiting for review

State on 22 December 2026, branch `phase3/net`.

- **Phase 2** is merged: [phase2-results.md](phase2-results.md).
- **Phase 3 (Objective 2)** is measured: [phase3-results.md](phase3-results.md). The stopping rule is met. The [draft verdict](objective2-verdict.md) waits for Tycho.
- **Phase 4 has not started.** It needs Tycho's go-ahead.
- **Planned for later:** the critical-position algorithm ([PLAN.md](PLAN.md), Phase 5).
- No pull request is open for `phase3/net`.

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

`python -m hce.serving JOBS.json` plays a jobs file on the Mac. `python -m hce.cloud play JOBS.json USD` deploys the committed code and plays it on Modal with a spending cap. Runs estimated above $10 need Tycho's agreement first, and spending stops at Tycho's $42.50 monthly limit.
