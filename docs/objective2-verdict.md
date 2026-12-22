# Would Max Deutsch's idea have worked with more time?

Draft for Tycho's review, 22 December 2026. Evidence: [phase3-results.md](phase3-results.md). Ratings are on our measured scale, from simulated players, with 95% margins.

**No. In simulation the approach is capped far below Carlsen's level (2900) at any amount of calculation we tested.** Scoring the position after each candidate, as he proposed, adds nothing we can measure to playing the first move that comes to mind.

Tycho accepted this on condition that its [likely criticisms](objective2-criticisms.md) are answered. Four of them need more experiments, and could change the wording below.

## What was reached

| Player | Rating | Hours per game |
| --- | --- | --- |
| 1500 intuition alone | 1448 ± 20 | 0 |
| The same, playing the first move to mind on critical moves (control) | 1752 ± 20 | 0 |
| Max's method: his network, trained on Stockfish, after each candidate | 1752 ± 20 | 39 |
| Extension: his network over three candidates, three replies, two answers | 1873 ± 20 | 174 |
| Counting material over lines one move longer, for comparison | 1885 ± 20 | 9 |
| Best result with a stronger player (2600 setting), his network over longer lines | 2134 ± 20 | 174 |

| "Worked" level | Max's own method | His network with lookahead |
| --- | --- | --- |
| 1800 | Not reached | Reached at 174 hours a game with about 21,000 digits memorised; counting material does it in 5.4 hours |
| 2200 | Not reached | Not reached, even by the 2600 setting |
| Carlsen (2900) | Not reached | Not reached |

**His conjecture**, that a 2200 to 2600 player using the method could threaten top players, needed about 2750. The best was 2134. The method's gain over the control was -8 and -12.

## Why

- **Not the teacher or the amount of data.** Stockfish scored about 10 million positions, against his 50,000. Doubling the data improved held-out loss by about 0.5%.
- **Mostly not the size.** Scoring only the position after one move, networks up to 1,024 first-layer units were at best slightly better than the control: 0.11 ± 0.09 points per 100 choices at 256 units, perhaps 12 Elo. This is not yet tested in matches.
- **Mainly the missing lookahead.** One move ahead, the danger is usually in the reply, and a network of this size does not see it. Stockfish's own far larger network does choose better this way, so the limit is one of size a person could manage, not of principle.
- **Time.** His second layer makes one three-way choice take 88 minutes.

By the plan's two classes: the training data and labels were circumstantial weaknesses, and fixing them did not help. Having no lookahead, and the cost of the dense layers, are intrinsic.

## The stopping rule

| Condition | Result |
| --- | --- |
| The last three architecture ideas each add under 10 Elo, by SPRT | Met. Against material over longer lines, which takes less time than any of them, they scored 45.2% (360 pairs), 46.9% (564) and 44.2% (300). All three tests reject a 10-point gain |
| Doubling data moves held-out loss by under 1% | Met: about 0.5% |

## What this does not show

- His published version, trained on Carlsen's games, was not rebuilt. It had a weaker teacher, but we did not measure it.
- The player is a simulation. Maia's 2200 and 2600 settings play at 1773 and 1912 here, so his conjecture was tested on strong club players, not masters.
- Human arithmetic errors and the ±50% cost checks were not run for the networks. Neither can rescue a method that gains nothing with unlimited time.
- Three leaner designs were tried, not every design in the plan's list, with one training seed each.
