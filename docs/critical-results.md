# Critical positions: how much a perfect warning adds

Measured on 22 to 24 December 2026, branch `phase3/net`. Order of work: [ADR 0006](adr/0006-critical-positions-before-phase-4.md). Ratings are on the scale of ADR 0003, with 95% margins.

## The warning

Stockfish (60,000 nodes) compares the best and second-best legal moves by expected score. Two versions:

- **Critical:** the best move leads by a set margin, 0.22 for the 1500 player. This is Tycho's definition.
- **Critical and not obvious:** the same lead times how unsure the player is of the likeliest move, at least 0.058. It leaves out most obvious recaptures.

On 6,000 held-out positions at 1500, a lead of 0.20 occurs about 2.8 times in 40 moves. In 74% of those the player's likeliest move is already right (`python -m hce.critical`).

## A player who otherwise plays their own move

480 to 600 games each. The thresholds were set for 2.5 warnings in 40 moves; games had fewer.

| Setting | Warning | Then | Rating | Gain over intuition alone | Warnings a game | Hours a game |
| --- | --- | --- | --- | --- | --- | --- |
| 1500 | None (Phase 1) | | 1448 ± 20 | | | 0 |
| 1500 | Critical | Plays the favourite | 1523 ± 29 | 75 ± 35 | 1.7 | 0 |
| 1500 | Critical | Counts material, 3 × 3 × 2 × 2 | 1494 ± 28 | 46 ± 34 | 1.5 | 0.5 |
| 1500 | Critical | Best of three | 1583 ± 28 | 135 ± 34 | 1.5 | |
| 1500 | Critical and not obvious | Counts material | 1566 ± 29 | 118 ± 35 | 1.6 | 0.6 |
| 1500 | Critical and not obvious | Best of three | 1631 ± 28 | 183 ± 34 | 1.7 | |
| 1500 | Own sense, least sure moves | Counts material | 1514 ± 28 | 66 ± 34 | 3.1 | 1.0 |
| 1500 | Own sense, least sure moves | Best of three | 1490 ± 27 | 42 ± 34 | 2.8 | |
| 2600 | None (Phase 1) | | 1912 ± 20 | | | 0 |
| 2600 | Critical | Best of three | 1972 ± 27 | 60 ± 34 | 1.7 | |
| 2600 | Critical and not obvious | Best of three | 2051 ± 27 | 139 ± 34 | 2.2 | |

"Best of three" is Stockfish choosing among the three candidates, so it is a ceiling. One test (critical and not obvious, counting material) stopped at the spending cap, short of its target.

Against the 200 Elo threshold ([ADR 0007](adr/0007-a-200-elo-threshold.md)): the best result, 183 ± 34, doesn't clear it, even with perfect warnings and perfect choices.

## A player who already plays the favourite when unsure

Running: `config/jobs/critical-favourite.json`.

## Regenerate

`python -m hce.cloud play config/jobs/critical-ceiling.json 3`, about $4.30 on Modal's meter, more than the cap, because the cap counts estimated prices.
