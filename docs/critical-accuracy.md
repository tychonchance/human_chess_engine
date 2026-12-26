# How accurate are checks for critical positions, and how long do they take?

Measured on 26 December 2026. Measures: [ADR 0008](adr/0008-accuracy-and-time-measures.md). Everything here regenerates with `python -I -m hce.habits` and `python -I -m hce.accuracy`.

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
