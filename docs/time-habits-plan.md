# How strong players already spend their time

Status: agreed by Tycho on 26 December 2026. The November file is downloaded (SHA-256 checked) and in `data/broadcast/raw`.

**Why.** At equal total time, thinking longer while 12 or more men are on the board beats a perfect critical warning ([results](critical-results.md)). Strong players probably already do something like that. A critical-moment algorithm is only worth learning if it beats their habits, so the habits should be the baseline instead of even spending.

**Scope.** This uses only games that are already published. No volunteers, and no contact with players. Players are numbered, not named, and only averages by rating group and the spread between players are reported.

## Source

[Lichess broadcasts](https://database.lichess.org/#broadcasts): over-the-board events relayed by Lichess, in monthly files, licensed CC BY-SA 4.0.

| File | Size | Games |
| --- | --- | --- |
| `lichess_db_broadcast_2026-11.pgn.zst` | 23.1 MB | 36,537 |
| `lichess_db_broadcast_2026-10.pgn.zst`, if more are needed | 22.6 MB | 35,430 |

Usable from the November file: 7,418 classical games with 655,227 moves by 4,305 players. The rest are mostly faster games, or lack a rating, an increment in the header, or a clock time.

## Steps

1. Keep classical games (at least 60 minutes a player at the start) where both ratings are known and every move has a clock time. Group the movers: 2400 to 2549, 2550 to 2649, 2650 and above.
2. Work out the time spent on each move: the fall in the player's clock, plus the increment. Leave out the opening moves up to the first think of a minute or more, which are mostly prepared.
3. Report the share of time by men on the board, by whether a capture is legal, and by moves left before the time control.
4. Label about 5,000 of the positions with Stockfish, as in `hce.thinking`. Compare the time spent on critical positions, and on those where a quick search goes wrong, with other positions at the same stage of the game.
5. Turn the averages into a time plan for the 2500, 2600 and 2700 Stockfish players, and replay the matches: habits alone, against habits plus each warning, at equal total time.

## What the answer means

- **If players already spend much more time on critical positions,** a warning has less to add, and step 5 shows how much is left.
- **If they only follow the stage of the game,** a warning could be worth the gain measured on top of the 12-man plan.

## Limits

- Players also think on their opponent's time, which clocks don't show.
- A long think may mean the position was hard, not that thinking longer helped.
- Stockfish limited by nodes doesn't get into time trouble or make human mistakes.
