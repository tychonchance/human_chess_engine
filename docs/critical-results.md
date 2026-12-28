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

## If the warned player thinks longer

Tycho's design of 24 December: the player thinks longer when warned, and that may change the move. No real players at this stage.

- **2500 and 2700:** full-strength Stockfish limited to 929 and 1,791 nodes a move, and to 8 times as many when warned. `UCI_Elo` players can't be used, because more time doesn't change how they weaken their move.
- **1500 and the 2600 setting (1912 on our scale):** Maia-3 looks three moves ahead along its own three likeliest moves for each side, and judges the end by its own value head (`src/hce/lookahead.py`). It takes no thinking time of its own.
- **Not obvious:** for Maia-3, the lead times how unsure the player is. For Stockfish, a lead where the player's first thought (a search an eighth as long) isn't the best move.

Gain over the same player without extra thinking, 384 to 600 games each (`python -m hce.gains`):

| Player | Critical | Critical and not obvious | Random moments | Not obvious, about twice as many |
| --- | --- | --- | --- | --- |
| 1500 | +93 ± 34 (1.4 a game) | +156 ± 34 (1.8) | +58 ± 34 (2.9) | +219 ± 34 (3.4) |
| 2600 setting | +11 ± 34 (1.7) | +113 ± 34 (2.4) | +27 ± 34 (3.2) | +163 ± 34 (4.6) |
| 2500 | +60 ± 39 (2.3) | +122 ± 39 (2.2) | +48 ± 39 (2.2) | +152 ± 39 (4.2) |
| 2700 | +18 ± 39 (2.2) | +50 ± 39 (2.1) | -2 ± 39 (2.3) | +101 ± 39 (4.2) |

- **A plain critical warning is a weak signal for strong players.** The 2500 and 2700 players already choose the best move in 96% and 98% of the positions it picked (`python -m hce.thinking`). It adds no more than thinking longer at random moments, within the margins.
- **The useful warning is "your first thought is wrong".** Per warning, it saves the 2500 player about six times as much as thinking longer on any move.
- **Stronger players gain less, not more,** in Elo and at the same number of warnings. The margins overlap between neighbours, but the order holds in both "not obvious" columns within each kind of player.
- **These are ceilings.** Warnings come from a much stronger engine, free of charge. Maia-3's value head probably judges better than a player of its rating: looking one move ahead already gives most of the gain. Stockfish gains more from extra time than a person is likely to.
- The extra thinking here is on top of the usual time. The next section holds total time fixed.

## At equal total time

Tycho, 24 December: the value of a warning is knowing when to spend time, so the total must stay the same ([ADR 0007](adr/0007-a-200-elo-threshold.md)). Each player below thinks longer on some moves and less on the rest, and plays the same Stockfish spending as many nodes on every move. Elo is corrected for small differences in the nodes really spent (243 Elo per doubling). 996 pairs of games give about ± 13, 504 about ± 19, 300 to 396 about ± 20 to 29 (`python -m hce.spending results`).

| Which moves get more time | Times as long | Longer thinks a game | 2700 | 2600 | 2500 |
| --- | --- | --- | --- | --- | --- |
| Perfect: critical | 4 | 17 | +66 | | |
| Perfect: critical and the first thought is wrong | 16 | 15 | +78 | | +146 |
| The same, fewer warnings | 16 | 4 | -17 | | |
| Own sense: the choice changed in the second half of the usual time | 2 | 24 | -16 | | |
| The manual's rule: a check, a threat or a good capture | 4 | 41 | +5 | +36 | +8 |
| Some capture is legal | 4 | 38 | +65 | +62 | +64 |
| **Control: 12 or more men on the board** | 4 | 36 | **+96** | **+90** | **+93** |

- **The control beats the perfect warnings at 2700.** Captures are rarer in endgames, so the capture check mostly saves time for the middlegame, and a plan that only counts men does that better.
- **Even spending is therefore too weak a baseline.** Nobody plays that way. A warning has to be measured on top of a sensible time plan.
- **On top of the plan, perfect warnings still help.** Both sides spent the same time to within 1% (996 pairs each, `python -m hce.spending results`):

  | Perfect warning | Times as long | Longer thinks a game | 2700 | 2600 | 2500 | Average |
  | --- | --- | --- | --- | --- | --- | --- |
  | Critical | 2 | 17 to 18 | +26 (13 to 38) | +14 (1 to 27) | +43 (30 to 56) | +28 ± 7 |
  | Your first thought is wrong | 4 | 16 | +21 (10 to 33) | +48 (36 to 60) | +61 (48 to 74) | +43 ± 7 |

  - "Your first thought is wrong" is worth more than critical, by 16 ± 10 on average.
  - It is worth less to stronger players: 40 ± 17 less at 2700 than at 2500. Critical shows no steady trend. Neither shows stronger players gaining more in Elo, but they do [put more of their mistakes right](critical-accuracy.md#do-stronger-players-use-a-warning-better) once warned, and have fewer to start with.
  - At 2700 and 2500 these replace four earlier matches in which one side spent 4% to 10% more time. Corrected for that, the earlier ones gave +26 and +28 at 2700, and +20 and +57 at 2500 (± 13 to 19), in line with the replays.
  - The gaps in the table above (perfect warnings and own sense against even spending at 2600 and 2500) were left unfinished, because even spending is too weak a baseline to learn from.
- **A real check on top of the plan:** the [attack count](critical-accuracy.md#matches-with-the-attack-count-28-december) adds 25 (11 to 38) at 2500 and 7 (-5 to 19) at 2700, before charging the time the check itself takes. [Charged its own time](critical-accuracy.md#does-a-check-earn-back-the-time-it-takes-28-december), it loses 27 and 38 for these Stockfish players, and slower checks lose more. That says nothing certain about people, whose gain from extra time is unknown.
- Two or four warnings a game are too few when time is fixed: about 10 longer thinks in 40 moves did best offline (`python -m hce.spending`).
- Offline loss predicts Elo well across the ladder of nodes (correlation 0.99). At 2700 it also predicted the plan (+89), the capture check (+86) and the critical warning (+89) roughly right, but put the "first thought is wrong" warning at +209, where matches gave +78.
- Real players at 2400 to 2549 spend 214 s a move with 24 or more men on the board, 98 s with 12 to 23, and 39 s below that ([accuracy and time](critical-accuracy.md)). So the plan is close to what they already do, and its gain over even spending is not something an algorithm would add.
- A person's endgames differ from Stockfish's, which needs few nodes there. The size of the plan's gain won't carry over to people.

## Regenerate

`python -m hce.cloud play config/jobs/critical-ceiling.json 3`, about $4.30 on Modal's meter, more than the cap, because the cap counts estimated prices.
