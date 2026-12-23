# A design is worth learning only if it adds 200 Elo

Status: threshold proposed by Tycho on 23 December 2026 (UTC). What the gain is measured against is not yet confirmed.

Learning one of these algorithms means memorising many values and practising mental arithmetic. If the gain is marginal, a player's time is better spent on puzzles, opening preparation and match play.

**Decision.** An algorithm is recommended to a human player only if it adds at least 200 Elo. This is a test of worth, on top of ADR 0004's test of usefulness (beating the control).

**Open: 200 above what?** The answer changes which designs pass.

| Design (1500 player) | Over intuition alone (1448) | Over the control (1752) |
| --- | --- | --- |
| Control: the favourite when unsure, no calculation | +304 | |
| Counting material over 3 × 3 × 2 × 2, 9 hours a game | +437 | +133 |
| Max's network over 3 × 3 × 2, 174 hours a game | +425 | +121 |
| Max's own method, 39 hours a game | +304 | 0 |
| Perfect warning, not obvious, then best of three (a ceiling) | +183 | Being measured |

Proposed: measure against the control. The control needs no learning, so a gain that it already provides can't justify an algorithm. No design tested so far passes on that basis.

The catch is the first of the [criticisms](../objective2-criticisms.md): the control plays a crowd's favourite, which one player may not know. Experiment A there would show the gain for a player who starts from their own move.

## Consequences

- Critical-position designs are judged against this threshold. A predictor has to do so with imperfect warnings, so a perfect warning must clear 200 by a margin.
- Gate 5 (300 Elo over the 1500 player's intuition) is unchanged until Tycho decides otherwise.
