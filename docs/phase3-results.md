# Phase 3 results so far

Measured on 21 and 22 December 2026, branch `phase3/net`. Order of work: [ADR 0005](adr/0005-phase-3-starts-with-distillation.md). Ratings are on the scale of ADR 0003, with 95% margins.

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

## Max's conjecture: a stronger player using his method

No time limit, 984 to 1,056 games each. Intuition alone is Phase 1's rating on the measured scale.

| Player | 2200 setting | 2600 setting | Hours per game |
| --- | --- | --- | --- |
| Intuition alone (Phase 1) | 1773 | 1912 | 0 |
| Control: first move to mind | 2004 ± 19 | 2102 ± 20 | 0 |
| Max's own method | 1996 ± 20 | 2090 ± 20 | 39 to 41 |
| Max's network, 3 × 3 × 2 | 2034 ± 20 | 2134 ± 20 | 164 to 174 |

- **Max's own method adds nothing for stronger players either**: 8 and 12 below the control, within the margins.
- **Over longer lines it adds about 30** (30 ± 28 and 32 ± 28), at over 160 hours a game.
- The best result, 2134, is over 600 short of the 2750 that would have supported the conjecture.
- Maia's 2200 and 2600 settings are Lichess blitz ratings and play at about 1770 and 1910 here, so this tests strong club players, not 2200 to 2600 over the board.

## Size search: scoring only the position after one move

Points lost per 100 choices on 5,000 held-out positions, with the best order rule for each. Trained on 9 million more scored moves (`hce.moves_data`).

| First-layer units | Lost | Gain over the control | Hours per calculation |
| --- | --- | --- | --- |
| Control | 3.72 | | 0 |
| 16 | 3.93 | -0.21 ± 0.22 | 1.4 |
| 64 | 3.67 | 0.04 ± 0.20 | 8.5 |
| 256 | 3.74 | -0.02 ± 0.21 | 28 |
| Stockfish's own network, no search | 2.58 | 1.14 ± 0.26 | not possible |

None of the three beats the control. A run with 1,024 units is not finished. The Stockfish row gives positions in check a one-move search, because it has no static score for them.

## Limits

- Castling rights were inferred in training from kings and rooks on their home squares, which affects 64 weights.
- The faithful copy on Carlsen's games was dropped (ADR 0005, addendum).

## Regenerate

`python -m hce.net weights/p3-max.json weights/p3-max-long.json`, then `python -m hce.serving config/jobs/p3-unlimited.json`. The networks and jobs are in the repository; The conjecture is `python -m hce.cloud play config/jobs/p3-conjecture.json 3` (about $1.40 on Modal).
