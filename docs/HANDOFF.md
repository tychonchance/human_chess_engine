# Handoff: Phase 1 complete, waiting for review

State on the evening of 13 December 2026, branch `phase1/engine`.

- **Phase 1** is built and measured: [phase1-results.md](phase1-results.md). Seven of eight criteria are met. The known-gap criterion failed and led to [ADR 0003](adr/0003-measured-rating-scale.md).
- **Phase 2 has not started.** It needs Tycho's go-ahead.
- Nothing is running on Modal. No pull request is open.

## Where things are

| What | Where |
| --- | --- |
| Datasets | `data/phase1/` on the Mac, and the Modal volume `hce-data` |
| Match logs | `results/raw/` on the Mac, and the Modal volume `hce-results` |
| First evaluator | `weights/tapered-p1.json` |
| Rating scale | `config/anchors.toml`, renewed with `python -m hce.anchors freeze` |
| Modal jobs | `config/jobs/*.json` |

`p1-ceiling` holds games spoiled by the chess-library mix-up; use `p1-ceiling-2`.

## Commands

```bash
.venv/bin/python -m hce.phase1
```

```bash
.venv/bin/python -m hce.cloud status
```

```bash
.venv/bin/python -m hce.train tapered weights/NAME.json
```

`python -m hce.cloud play JOBS.json USD` deploys the committed code and starts matches with a spending cap. Runs estimated above $10 need Tycho's agreement first, and spending stops at $35 in any month.
