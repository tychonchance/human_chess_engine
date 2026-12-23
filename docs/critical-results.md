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

A perfect warning with a perfect choice of three rates 1862 ± 23 after 816 games, 110 ± 30 above the same player without warnings (1752 ± 20). The remaining two ratings were stopped, because Tycho judged that this baseline doesn't reflect real players (ADR 0007).

## If the warned player chooses like a stronger human

A warned player won't choose perfectly. Here their odds over the three candidates become those of a higher Maia-3 setting, only on the warned moves. Expected score saved per game of 40 moves, 3,000 held-out positions per rating, perfect warnings that leave out obvious moves (`python -m hce.response`):

| Player | Warnings a game | Chooses like 1900 | Like 2300 | Like 2600 | Like 2600, at random positions | Perfectly |
| --- | --- | --- | --- | --- | --- | --- |
| 1500 | 2.5 | 0.07 ± 0.02 | 0.14 ± 0.03 | 0.17 ± 0.04 | 0.04 | 0.33 |
| 1500 | 5 | 0.10 ± 0.02 | 0.21 ± 0.04 | 0.26 ± 0.04 | 0.08 | 0.53 |
| 1500 | 10 | 0.14 ± 0.02 | 0.30 ± 0.04 | 0.37 ± 0.05 | 0.16 | 0.78 |
| 2200 | 2.5 | | | 0.05 ± 0.01 | 0.01 | 0.32 |
| 2200 | 5 | | | 0.08 ± 0.02 | 0.02 | 0.47 |
| 2200 | 10 | | | 0.11 ± 0.02 | 0.05 | 0.69 |

- As a rough guide, 0.27 points a game is worth 200 Elo: playing every move at the 2600 setting saves a 1500 player 0.63, and the two settings are 464 Elo apart in matches.
- So a 1500 player needs about 5 to 10 perfect warnings a game, and must choose like the 2300 to 2600 setting each time.
- With the player's odds unchanged, a warning is worth nothing. The result rests on how far a warning shifts them.
- Knowing where to think is worth two to four times as much as thinking equally hard at random positions.
- In about a third of the warned positions, the right move is not among the three candidates.
- Maia-3 gets no better above its 2600 setting: at 3000 it chooses about as well as at 2600, and at 3500 and above worse. So this method can't test players above that level.


## Regenerate

`python -m hce.cloud play config/jobs/critical-ceiling.json 3`, about $4.30 on Modal's meter, more than the cap, because the cap counts estimated prices.
