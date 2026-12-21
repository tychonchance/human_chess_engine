# Phase 3 results so far

Measured on 21 December 2026, branch `phase3/net`. Order of work: [ADR 0005](adr/0005-phase-3-starts-with-distillation.md). Ratings are on the scale of ADR 0003, with 95% margins.

## Max's network, distilled from Stockfish

773→16→16→1, 12,640 weights plus 33 offsets, rounded to at most two digits (about 21,000 digits to memorise). Trained on Stockfish's scores of 9.0 million fishtest positions, 0.9 million Lichess positions with ranked candidates, and 0.54 million whole calculations. Rounding costs nothing on held-out positions.

| Player (1500 intuition, no time limit) | Rating | Minutes per calculation | Hours per game |
| --- | --- | --- | --- |
| Control: first move to mind (Phase 2) | 1752 ± 20 | 0 | 0 |
| Max's own method: score the position right after each candidate | 1752 ± 20 | 88 | 39 |
| Material, 3 × 3 × 2 (Phase 2) | 1839 ± 20 | 10.7 | 5.4 |
| Max's network, 3 × 3 × 2 | 1873 ± 20 | 336 | 174 |
| Material, 3 × 3 × 2 × 2 (Phase 2) | 1885 ± 20 | 17.2 | 9.0 |

- **Max's own method adds nothing**, even with Stockfish as the teacher. The best setting found offline only overrules the first move to mind for a lead of 1.5 pawns.
- **At the end of longer lines the network does help**, by 34 ± 28 over material on the same lines. One more step of material does at least as well in a twentieth of the time.
- **Verdict under ADR 0005:** it beats the control but not material's 1885, so this size is ruled out. It was not rated at 5 hours a game, where a single calculation would not fit.

## Is training the limit?

Held-out choices after looking at three replies, points lost per 100 choices (control 3.62):

| Network | Lost |
| --- | --- |
| Max's size | 3.39 |
| Max's size, three times the training | 3.35 |
| 256 and 32 units instead of 16 and 16 | 3.24 |

More training or size helps a little. Not yet tested: doubling the data, which the plan's stopping rule asks for.

## Limits

- Castling rights were inferred in training from kings and rooks on their home squares, which affects 64 weights.
- The faithful copy on Carlsen's games, and Max's conjecture at 2200 and 2600, have not been run.

## Regenerate

`python -m hce.net weights/p3-max.json weights/p3-max-long.json`, then `python -m hce.serving config/jobs/p3-unlimited.json`. The networks and jobs are in the repository; Modal was not used.
