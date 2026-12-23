# A design is worth learning only if it adds 200 Elo

Status: accepted by Tycho on 23 December 2026 (UTC).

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

- Critical-position designs are judged against this threshold, for a player who otherwise plays their own move. A predictor has to do so with imperfect warnings, so a perfect warning must clear 200 by a margin.
- Experiment A of the [criticisms](../objective2-criticisms.md), where the player starts from their own move, becomes the main test of Max's method for the paper.
- Gate 5 (300 Elo over the 1500 player's intuition) is unchanged until Tycho decides otherwise.
