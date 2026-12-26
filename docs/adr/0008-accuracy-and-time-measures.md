# Judge the critical-moment algorithm by its accuracy and its time as well as Elo

Status: decided by Tycho on 26 December 2026. Adds to [ADR 0007](0007-a-200-elo-threshold.md), whose Elo test at equal total time stays.

Elo gained depends on who is playing. A player with a good sense of danger already slows down at the right moments, and gains little from a warning. A player with a poor one may gain a lot. So one Elo figure can't describe the algorithm, and matches between limited Stockfish players say little about any particular person.

**Decision.** Every version of the algorithm also reports two measures that don't depend on the player:

1. **Accuracy:** how well it tells critical positions from others.
2. **Time to calculate:** seconds a move, and the average and total for games of 20, 30, 40 and 60 moves, from `config/costs.toml`, with every constant at ±50%.

What it is worth to a player is then reported for different levels of danger sense, not as one number.

## How they are measured

- Positions come from published classical games with clock times, so the moves, ratings and thinking times are real (`hce.habits`, `hce.accuracy`). Players are numbered, never named.
- Accuracy is the chance that the check ranks a critical position above an ordinary one. 50% is a coin toss and 100% is perfect. Beside it: how many moves it flags, the share of critical positions it flags, and the share of its flags that are right.
- Accuracy is reported for two targets, because many critical positions are recaptures that everyone sees: all critical positions, and only those where a player of that rating would probably go wrong. The second is the one that matters.
