# How accurate are checks for critical positions, and how long do they take?

Measured on 26 December 2026. Measures: [ADR 0008](adr/0008-accuracy-and-time-measures.md). Everything here regenerates with `python -I -m hce.habits`, `python -I -m hce.accuracy` and, for the parts of 28 December, `python -I -m hce.forcing`.

## The games

[Lichess's broadcast file for November 2026](https://database.lichess.org/#broadcasts) (CC BY-SA 4.0): 7,418 classical games with a clock time on every move, 655,227 moves, 4,305 players. Opening moves are left out up to each player's first think of a minute. Stockfish (60,000 nodes) labelled 15,000 positions, 3,000 from each of five rating groups, and Maia-3 said how often a human of that rating would find the best move.

## Where players already spend their time

| Rating | Players | Seconds a move, 24 or more men | 12 to 23 | Under 12 | Costly mistakes in 40 moves | Of them, played faster than usual |
| --- | --- | --- | --- | --- | --- | --- |
| Under 2000 | 2,460 | 198 | 91 | 34 | 2.7 | 32% |
| 2000 to 2199 | 806 | 214 | 92 | 34 | 2.1 | 28% |
| 2200 to 2399 | 622 | 214 | 94 | 35 | 1.8 | 28% |
| 2400 to 2549 | 329 | 214 | 98 | 39 | 1.4 | 27% |
| 2550 to 2649 | 61 | 218 | 99 | 45 | 0.9 | 24% |
| 2650 and above | 23 | 149 | 70 | 22 | 0.5 | 35% |

A costly mistake loses at least 0.10 in expected score. "Usual" allows for the time left, the move number, the men on the board and the rating.

- **Players already save their time for the middlegame,** as the 12-man plan does. So that plan is close to their habits, and a warning should be measured on top of it, as in [the matches](critical-results.md).
- **Players already sense danger.** They think longer than usual before most costly mistakes. The top group is too small to read much into.

## What players do in critical positions

| Position | In 40 moves | Median time | Played the best move | Made a costly mistake | Share of all costly mistakes |
| --- | --- | --- | --- | --- | --- |
| Critical: the best move leads by 0.20 | 2.5 | 7 s | 98% | 2% | 3% |
| Hidden: leads by 0.10, and a human finds it less than half the time | 1.2 | 48 s | 76% | 16% | 13% |
| Leads by less than 0.10 | 35 | 61 s | 48% | 4% | 84% |

**Critical positions, as first defined, are not where players go wrong.** About 60% come right after a capture, and the best move is usually obvious. Most costly mistakes come where several moves are good and the player picks a bad one. The algorithm should look for positions where this player is likely to go wrong.

## Accuracy

The chance that a check ranks such a position above an ordinary one. 50% is a coin toss. Margins: about ± 2 points for critical, ± 3 for hidden, ± 0.4 for real mistakes (513,312 moves).

| Check | Critical | Hidden | Real costly mistake | Of 10 flags in 40 moves: share of mistakes caught |
| --- | --- | --- | --- | --- |
| 12 or more men | 50% | 51% | 53% | flags 35 moves |
| A capture is legal | 54% | 53% | 54% | flags 32 moves |
| The manual's rule | 64% | 58% | 50.5% | flags 27 moves |
| Points, short: captures I have, men bearing on my king, men left | 57% | 60% | 60% | 35% |
| Points, long: also checks, threats, good captures, last move a capture | 41% | 57% | 62% | 37% |
| **The player's own sense:** how long they really thought | 21% | 51% | **64%** | 40% |
| Own sense and short points together | 33% | 56% | **67%** | 45% |

Flagging 10 of 40 moves at random would catch 25%. The points are weights fitted to real mistakes in half of the games and tested on the other half.

- The manual's rule spots recaptures and says nothing about mistakes.
- No simple check beats the player's own sense, but the short points add to it. The long points add nothing more.
- Own sense improves with rating, from 64% under 2000 to 67% ± 3% at 2550 and above.

## Time to calculate

Average over every move of real games within two moves of each length. The steps are my guess, the prices are in `config/costs.toml`. In brackets: every price at -50% and +50%.

| Check | Seconds a move | 20 moves | 30 moves | 40 moves | 60 moves |
| --- | --- | --- | --- | --- | --- |
| A capture is legal | 5 | 2 min (1 to 2) | 2 (1 to 4) | 3 (2 to 5) | 5 (2 to 8) |
| The manual's rule | 13 | 4 (2 to 6) | 6 (3 to 9) | 8 (4 to 13) | 13 (6 to 19) |
| Points, short | 17 | 6 (3 to 8) | 8 (4 to 13) | 11 (6 to 17) | 17 (8 to 26) |
| Points, long | 35 to 37 | 12 (6 to 18) | 18 (9 to 27) | 24 (12 to 37) | 35 (18 to 53) |
| Time a player really used | | 54 | 78 | 91 | 106 |

## Forced and not forced (28 December)

Tycho asked for critical positions where the moves are not forced. The usual definitions: a **forcing move** is a check, a capture or a threat, which leaves the opponent few sensible replies ([Chess Tactics](https://www.chesstactics.org/introductory-matters/the-elements-of-tactics_a-primer/the-forcing-move/1_3_3_1.html)), and a **forced move** is one that has to answer a threat ([Chess.com](https://www.chess.com/terms/forced-move-chess)). Sources differ on which threats count. Here they are threats to mate, or to win a man that is undefended or worth more than its attacker. "Forced" means that the opponent's last move was forcing (`python -I -m hce.forcing`).

| Position | In 40 moves | Median time | Played the best move | Made a costly mistake | Share of all costly mistakes |
| --- | --- | --- | --- | --- | --- |
| Any | 40 | 54 s | 53% | 4.3% | 100% |
| Best move leads by 0.10, forced, and the answer is forcing too (recaptures) | 2.9 | 8 s | 97% | 2.6% | 4% |
| Leads by 0.10, forced, quiet answer | 0.8 | 22 s | 89% | 8.6% | 4% |
| **Leads by 0.10, not forced, forcing answer** | 0.7 | 46 s | 83% | 12.5% | 5% |
| **Leads by 0.10, not forced, quiet answer** | 0.4 | 36 s | 81% | 14.2% | 3% |

- **Critical positions that are not forced are dangerous but rare.** Players go wrong in about 13% of them, three times the usual rate, but there is only about one in a game and they hold 8% of costly mistakes.
- So this and "where a player is likely to go wrong" are different targets. The second covers far more.

## The attack count: a better check

About 40 combinations of things a person can see were compared on 513,312 real moves. Whether material is level, and how many men attack each other, carry most of the signal. King safety, threats and forced moves add little.

> If material is within 2 points, count every attack of a man on an enemy man, both sides. **6 or more is a warning.** With under 2 minutes a move left, 3 or more is.

| Check | Accuracy at real costly mistakes | Of 10 flags in 40 moves: share of mistakes caught | Seconds a move | 20 moves | 30 | 40 | 60 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Points, short (above) | 60% | 35% | 17 | 6 min | 8 | 11 | 17 |
| **Attack count**, ranked by points | 64% | 41% | 13 | 4 min (2 to 7) | 7 (3 to 10) | 9 (4 to 13) | 12 (6 to 18) |
| The player's own sense | 64% | 40% | | | | | |
| **Own sense and attack count** | 68% | 47% | 13 | 4 | 7 | 9 | 12 |

- Margins are ± 0.4 points. For the ranking, level material counts 10 and little time 3. As the plain yes or no rule above, it warns on 17 of 40 moves, catches 62% of mistakes, and scores 60%.
- It works about equally at every rating (63% to 65%). The best 2550+ players' own sense is better (67% ± 3%), and the two together reach 70% ± 3%.
- It is no good at finding quiet, unforced critical positions (54% ± 5%), and fair at all unforced ones (59% ± 3%).
- Every check still has many false alarms: about 9 in 10 flags fall on moves the player would get right.
- The size of the thresholds was chosen on the same games. A second month of games would be a cleaner test.
- Knowing Stockfish's evaluation would reach 73% ± 2% by itself on 13,407 of the positions, because mistakes gather where one side is better but not yet winning. With a typical error of one pawn it falls to 61%, so a person would need to judge positions to about half a pawn.

## Matches with the attack count (28 December)

The warning doubles the thinking time on the moves it picks, on top of the 12-man time plan, against the plan alone (996 pairs each, about 10 longer thinks a game, `python -m hce.spending results`):

| Player | Elo gained | Corrected for a small time difference |
| --- | --- | --- |
| 2500 | **+25 (11 to 38)** | +19 |
| 2700 | +7 (-5 to 19) | +4 |

- At 2500 this is the first check a person could do that gains on top of a sensible time plan. At 2700 no gain is shown.
- **The time the check itself takes is not charged.** 13 s a move is about 9 of the 91 minutes that players used for 40 moves. At Stockfish's exchange rate (243 Elo for twice the time) that costs about 35 Elo, more than the gain, and [matches confirm it](#does-a-check-earn-back-the-time-it-takes-28-december).

## Other algorithms, and Max's network with a new target

Tycho, 28 December: try a small network trained on Stockfish's evaluations, which is Max's idea with a different target, and others (`python -I -m hce.alarm`). The networks have Max's inputs (each man on each square, and castling rights), seen from the player's side. The target is how likely a player is to lose 0.10 or more, from Stockfish's scores of Maia-3's three likeliest moves in 881,001 Lichess positions. None of the real games were used for training. All figures are for 513,312 real moves; margins are ± 0.4 points.

| Check | Accuracy | Mistakes caught by 10 flags | With own sense and time left | Seconds a move | In 40 moves |
| --- | --- | --- | --- | --- | --- |
| Own sense alone | 64% | 40% | 65% | 0 | 0 |
| Attack count | 64% | 41% | 68% | 13 | 9 min |
| Danger table: one number per man and square | 64% | 42% | 69% | 18 | 12 min |
| Up to 4 yes/no questions | 64% | 41% | 69% | 19 | 13 min |
| Up to 6 yes/no questions | 66% | 42% | 70% | 20 | 13 min |
| **Network, 2 units** | 67% | 45% | 70% | 47 | 31 min |
| **Network, 4-4** | **68%** | 45% | **71%** | 176 | 2 h |
| Network, 16-16 (Max's size) | 67% | 44% | 71% | 1,315 | 15 h |
| Network, 64-32 | 64% | 40% | 68% | 4,980 | 55 h |
| Network, 256-32 | 59% | 36% | 67% | 11,263 | 125 h |

- **Max's idea works better for this target than for judging moves, and it needs very few units.** Two units beat every simple check, and four are the best of all.
- **Bigger is not better here.** The largest networks learn the training positions by heart. Stopped earlier or held back more, 16-16 reached 65% to 67%, 64-32 64% to 65% and 256-32 64%. More positions might help them, but they are far too slow for a person anyway.
- **Stockfish's evaluations teach more than real mistakes do.** Trained on real moves from other games instead, 16-16 managed 59% to 62% on one fifth of the games, because one move by one player is a noisy lesson.
- The 2-unit network is 1,549 numbers of two digits. Rounding to two digits loses nothing; one digit loses 5 points.
- **Checking the chosen move helps little.** Asking the same questions about the position after the intended move ("what can they capture or threaten?") gives 65%, and a 16-16 network there 68%. Players at this level rarely miss a simple threat.
- **Only before quick moves:** half of moves are played faster than usual, and hold 30% of costly mistakes. Checking only those halves the time (4 minutes a game for the attack count) and keeps the accuracy (65%), but can catch at most those 30%.
- Nothing passes 71%, even with the player's own sense. Much of what makes a player go wrong is not on the board.

## Does a check earn back the time it takes? (28 December)

For Stockfish players, no. For people, unknown: Tycho decided on 28 December that Stockfish's gain from extra time must not be assumed to match a person's. Each check was played again on top of the time plan, now charged its own time. Real players spend 136 s on a move, so a check of 13 s leaves 90% of the thinking, and the opponent, who uses the plan alone, keeps all of it (504 pairs each, `config/jobs/spending-charged.json`, `python -m hce.spending results`).

| Check | Seconds a move | 2500, time charged | 2700, time charged | Without the charge, 2500 | 2700 |
| --- | --- | --- | --- | --- | --- |
| Attack count | 13 | -27 (-46 to -9) | -38 (-55 to -22) | +16 ± 11 | +2 ± 10 |
| Up to 6 yes/no questions | 20 | -30 (-49 to -12) | -37 (-53 to -21) | +21 ± 19 | +21 ± 17 |
| Network, 2 units | 47 | -135 (-156 to -115) | -137 (-155 to -119) | +6 ± 20 | +2 ± 18 |

"Without the charge" adds back 243 Elo for each doubling of time; for the attack count it includes the earlier matches. The players have no clock, so the questions leave out the one about time left (65% accuracy) and the attack count its rule for time trouble.

- **All three lose Elo for Stockfish players once their own time counts.** The 2-unit network is the most accurate of the three on people's mistakes and gains the least here, so accuracy on people doesn't carry over neatly to Stockfish players.
- **For Stockfish players the budget is tiny.** A check breaks even at the time whose loss equals its gain:

| Warning | Gain without the charge | Most it may take |
| --- | --- | --- |
| Up to 6 questions | +21 | 8 s a move |
| Attack count at 2500 | +16 | 6 s |
| Perfect "your first thought is wrong", 2500 | +61 | 22 s |
| The same, 2600 | +48 | 17 s |
| The same, 2700 | +21 | 8 s |

- **These budgets are not limits for people.** They rest on 243 Elo for each doubling of time, measured between Stockfish players. How much a person gains from extra time has not been measured here, so no check is ruled out for people by this section.
- A player who already counts attacks while thinking pays less than the full charge.

### Still to try

1. **Checks that take 6 s or less:** keeping the attack count up to date instead of recounting, looking only at level material and time left, or "two moves seem equally good" (with Maia-3's odds: 60% ± 2.5% alone, 65% with own sense).
2. **Practise with the network away from the board.** A player guesses the danger, then sees the 4-4 network's answer. If their own sense improves, it costs no time in a game. This needs real people.
3. **A network for one player,** trained on that player's own mistakes. It needs several hundred of their games, and would also have to be used away from the board.

## How large must a network be to spot 95% of critical positions? (29 December)

Larger than anything trained here, and far beyond a person. Tycho asked for the smallest network that identifies critical positions with 95% accuracy. A position is critical here when Stockfish's best move leads its second best by 0.20 or more in expected score: 1 position in 16, or about 2.5 in 40 moves. "Never critical" would be right 94% of the time, so 95% here means catching 95% of the critical positions and also being right about 95% of the ordinary ones.

The networks learnt from 3.6 million Lichess positions with Stockfish's 5,000-node scores, and were tested on 15,000 positions of real classical games (953 critical) labelled with 60,000 nodes (`src/hce/spotter.py`). "Both right" is the share of critical and of ordinary positions judged correctly, at the threshold where the two are equal. Its 95% margin is about ±1.3 points.

| Network | Numbers to memorise | Both right | Ordinary positions flagged when 95% of critical ones are caught | Multiplications for one position | By hand, for one position |
| --- | --- | --- | --- | --- | --- |
| 2 units | 1,555 | 71% | 85% | 50 | 5 minutes |
| 4-4 | 3,127 | 72% | 74% | 107 | 11 minutes |
| Max's 16-16 | 12,691 | 73% | 68% | 520 | 52 minutes |
| 256-32 | 206,211 | 73% | 66% | 8,158 | 14 hours |
| Sliding, one block used 6 times | 10,211 | 79% | 51% | 729,000 | 51 days |
| Sliding, 32 channels, 4 blocks | 115,659 | 81% | 48% | 1.7 million | 4 months |
| Sliding, 64 channels, 6 blocks | 493,707 | 82% | 44% | 9.2 million | 21 months |
| Sliding, 128 channels, 8 blocks | 2,429,963 | **83%** | 41% | 42 million | 8 years |

Hand times are non-stop, for a position worked out from nothing, with one multiplication and one addition of 3 s each for every input that isn't zero. Updating only what a move changes makes the first four several times faster. The sliding networks use the same small pattern detectors all over the board and are also told how many men attack each square. Training the small networks with other settings moved them by 2 points or less, apart from 2 units and 4-4 with attack counts, which are unreliable and are left out here.

The same test for others:

| Judge | Both right | Ordinary positions flagged when 95% of critical ones are caught |
| --- | --- | --- |
| Strong players, by how fast they moved | 72% | 71% |
| Maia-3, by how sure it is of one move | 78% | 66% |
| Stockfish searching 50 positions | 83% | 53% |
| Stockfish searching 1,000 positions | 86% | 49% |
| Stockfish searching 5,000 positions | 93% | 14% |
| Stockfish searching 20,000 positions | **96%** | 2% |

- **No network reached 95%,** so its minimum size isn't known. Every network here, up to 2.4 million numbers, falls short with 3.6 million positions to learn from.
- **A rough guess is 7 billion numbers** (2 to 160 billion), learning from some 10 billion positions. It carries the trend of 13 sliding networks on to 95% (`python -m hce.spotter size`), over a thousand times beyond the largest one. It isn't a proven lower bound: a better design could need far fewer. Growing the network without more positions would hardly help.
- **Looking ahead is what works.** Stockfish passes 95% by searching between 5,000 and 20,000 positions, each scored by a network of about 90 million numbers.
- **The arithmetic is further out of reach than the memory.** The most digits of pi anyone has recited is [70,000](https://guinnessworldrecords.com/world-records/most-pi-places-memorised), so 10,000 to 25,000 numbers of two or three digits are near the limit of memory. That is enough for 79%, but at 51 days a position.
- **What a person could work out during a game stops at about 71% to 73%,** no better than what strong players' own pace already shows (72%).

### Critical positions that are not forced

Forced means that the opponent's last move was a check, capture, promotion or new threat. In 86% of critical positions it was, and there the best move is often plain. Strong players played the best move in 97.6% of all critical positions, taking 7 s at the median, against 50% and 59 s in ordinary ones. Unforced critical positions come up 0.36 times in 40 moves; there they found the best move 92.6% of the time and took 20 s.

They are also harder to spot: 78% both right for the largest network, 68% for Max's 16-16, 66% for strong players' own pace and for Maia-3, and 96% for Stockfish searching 20,000 positions. Only 135 were tested, so these figures are good to about ±4 points.

So positions that are critical by this definition are mostly not the ones where strong players go wrong. A warning is worth more where a player's first thought is wrong, as in [the matches](critical-results.md).

### Limits of this test

- A different definition of critical would give different figures. Leaving out positions with a lead between 0.10 and 0.20, where Stockfish often changes its mind, adds only about 1 point.
- The balancing threshold was chosen on the test positions, which flatters every row slightly.
- How well the networks do on Lichess positions is the same as on real games, so the kind of position isn't what holds them back.
- The networks were not rounded to two or three digits, which would cost a little accuracy.

## Do stronger players use a warning better?

Tycho, 28 December: a 2700 player misses fewer critical positions, but once told, is more likely to find a difficult move. Stockfish's choices after different amounts of thinking, in 4,000 positions, support both halves (`python -I -m hce.forcing stronger`):

| Player | Own choices losing 0.05 or more, in 40 moves | Share of that loss won back with 4 times the thinking |
| --- | --- | --- |
| 2500 | 3.7 | 62% |
| 2600 | 3.3 | 60% |
| 2700 | 3.0 | 68% |

The 2700 player wins back 0 to 13 points more than the 2500 player (95%), and 2600 does not fall between them, so the second half is likely but not certain. Fewer chances and better use nearly cancel out: the total saved is 0.27 and 0.24 points in 40 moves. In [the matches](critical-results.md) the "first thought is wrong" warning also fired where the 2700 player would have seen the move anyway, which understates its value to them. These are Stockfish players, which don't find moves counter-intuitive the way people do.

## Does it depend on the player?

Danger sense here is how much slower a player is on their costly mistakes than on moves that lose nothing. Players are sorted by half of their games and measured on the other half.

| Danger sense | Rating | Costly mistakes in 40 moves | Played faster than usual | Quick costly mistakes in 40 moves |
| --- | --- | --- | --- | --- |
| Poor third | 2051 | 2.19 | 32% | 0.70 |
| Middle third | 2066 | 2.19 | 29% | 0.64 |
| Good third | 2097 | 2.06 | 28% | 0.59 |

Players do differ, but less than expected: the poor third make about a fifth more quick mistakes than the good third. One month gives most players only a few games, so many are sorted wrongly and the true difference is larger than this.

## Limits

- Time spent is not quite the player's sense beforehand: a long think may itself show that the position was hard.
- Players also think on their opponent's time.
- A mistake can come from anything, so no check could reach 100%. Combining Stockfish's lead with Maia-3's odds, which no human could do, gives about 72%.
- Lichess's evaluations and Stockfish's labels come from separate searches.
