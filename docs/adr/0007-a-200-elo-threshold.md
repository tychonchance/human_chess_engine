# A design is worth learning only if it adds 200 Elo

Status: accepted by Tycho on 23 December 2026 (UTC). Amended on 24 December: the threshold doesn't apply to the critical-moment algorithm (see the end).

Learning one of these algorithms means memorising many values and practising mental arithmetic. If the gain is marginal, a player's time is better spent on puzzles, opening preparation and match play.

**Decisions.**

1. An algorithm is recommended to a human player only if it adds at least 200 Elo to **the player's own rating**: the same simulated player, unaided. This is a test of worth, on top of ADR 0004's test of usefulness.
2. Gains from things players already do don't count. Real players already count trades and already prefer the move that comes to mind first, and the intuition model learnt from games in which they did. So the gains below from the favourite move and from counting material are unlikely to appear in reality.

| Design (1500 player) | Over intuition alone (1448) | Over the control (1752) |
| --- | --- | --- |
| Control: the favourite when unsure, no calculation | +304 | |
| Counting material over 3 × 3 × 2 × 2, 9 hours a game | +437 | +133 |
| Max's network over 3 × 3 × 2, 174 hours a game | +425 | +121 |
| Max's own method, 39 hours a game | +304 | 0 |
| Perfect warning, not obvious, then best of three (a ceiling) | +183 | +110 ± 30 |

Under decision 2 none of these passes: the first two rows are what players already do, and the networks' gain beyond them is under 200.

## Consequences

- Experiment A of the [criticisms](../objective2-criticisms.md), where the player starts from their own move, becomes the main test of Max's method for the paper.
- Gate 5 (300 Elo over the 1500 player's intuition) is unchanged until Tycho decides otherwise.

## Amendment: the critical-moment algorithm (Tycho, 24 December 2026)

The threshold is for algorithms that replace a player's judgement and take long to learn. The critical-moment algorithm does something else: it tells a player when to spend their time. Tycho's reasons:

- Time is a critical resource in chess, so knowing when to spend it has value in itself.
- The number of warnings needn't be two a game.
- A small gain is worth more at the top. On the list of 1 December 2026, the player ranked 31st has 2702 ([source](https://chessbinder.com/players/top), read from FIDE that day). Fifty more points would make them about 9th, and 18 more about 20th.

So this algorithm is judged by the Elo it adds **at equal total thinking time**, against the same player spending it evenly and against the player's own sense of when to think. The number of warnings, and how much longer to think on each, are chosen by experiment. A gain counts when a direct match shows it is above zero. No other minimum is set.
