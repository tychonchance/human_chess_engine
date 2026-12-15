# Phase 2 results

Measured on 14 December 2026, branch `phase2/linear`. Ratings use the measured scale of [ADR 0003](adr/0003-measured-rating-scale.md), with 95% margins that leave out the scale's own uncertainty. Match tables regenerate from raw logs with `python -m hce.phase2`.

## Summary

- **Looking further beats scoring better.** Within 5 hours a game, the strongest design counts only material, but follows each line one move further and settles the captures at its end. It rates 1834 ± 20 and uses 3.3 hours.
- **The rich linear evaluator does not earn its time.** In direct matches at the same 5-hour limit it does not beat material alone, or the published PeSTO tables. Baseline A therefore fails its main criterion.
- **Most of the gain over intuition needs no calculation.** A player who plays the first move that comes to mind on critical moves, and never calculates, rates 1752 ± 20, against 1448 ± 20 for intuition alone. Of the best design's gain of 386 points, calculation adds 82 ± 28.
- **More time stops helping at about 17 minutes a move.** Material over longer lines rises from 1810 ± 20 at 5 minutes to 1885 ± 20 at 17, then stays there (1884 ± 27 at 23 minutes). That is 9 hours a game or more, far from 2900.
- **Whole numbers lose nothing.** Rounded weights scored 50.0% against exact ones over 1,584 pairs.
- **This corrects Phase 1.** Its evaluator rated 1715 ± 20 in the same set of matches, no better than that control. The 260-point gain reported then came from preferring likelier moves, not from calculating.

## Strength and human time

All players use 1500 intuition and the own-sense trigger (top move under 63% likely), about 28 to 31 critical moves a game.

| Player | Limit | Rating | Minutes per calculation | Hours per game |
| --- | --- | --- | --- | --- |
| Intuition alone (Phase 0) | | 1448 ± 20 | | 0 |
| Control: first move to mind, no calculation | | 1752 ± 20 | | 0 |
| Phase 1 evaluator | 5 h | 1715 ± 20 | 7.4 | 3.3 |
| Material, deeper lines | 5 h | **1834 ± 20** | 7.5 | 3.3 |
| Material, deeper lines, plus one rich score per candidate | 5 h | 1784 ± 20 | 9.9 | 2.7 |
| Material, 2 × 2 × 1 | none | 1810 ± 20 | 5.4 | 2.5 |
| Material, 3 × 3 × 2 | none | 1839 ± 20 | 10.7 | 5.4 |
| Material, 3 × 3 × 2 × 2 | none | 1885 ± 20 | 17.2 | 9.0 |
| Material, 3 × 3 × 3 × 3 | none | 1884 ± 27 | 23.0 | 12.4 |
| Material 3 × 3 × 2, plus one rich score per candidate | none | 1848 ± 20 | 21.3 | 11.1 |
| Rich evaluator at every line's end, 3 × 3 × 2 | none | 1871 ± 20 | 43.8 | 21.9 |
| Perfect judge on the same moves (Phase 0) | | 2272 | | |

The 1834 is the best of several similar designs rated the same way (1805 to 1834), so it probably flatters the design a little.

A pattern such as 3 × 3 × 2 means three candidates, three replies to each, and two answers to each reply.

## The recommended player

1. On a move where you feel unsure, take your first three candidates, likeliest first.
2. Follow each through the opponent's likely replies and your own likely answers.
3. At the end of each line, settle the captures by counting pieces, then count material (pawn 1, knight 3, bishop 3, rook 5, queen 9).
4. Play the first candidate unless the second beats it by more than 20 centipawns, or the third by more than 110.

Material scores move in whole pawns, so step 4 means: the second must win at least a pawn, and the third at least two.

It needs five memorised values, at most 22 numbers held at once, and up to 11 moves visualised.

| Cost guesses | Rating within 5 hours |
| --- | --- |
| As configured | 1834 ± 20 |
| All 50% higher | 1783 ± 20 |
| All 50% lower | 1849 ± 20 |

With every step 50% slower, the lead over the control shrinks to 31 ± 28. It is still above zero, but barely.

## Time and triggers, within 5 hours

| Choice | Rating |
| --- | --- |
| Adaptive: more time on harder choices | 1834 ± 20 |
| Even: the same time on every critical move | 1813 ± 20 |
| A few long thinks on the hardest choices | 1780 ± 20 (6 calculations a game, 23 minutes each) |
| Written rule instead of feeling unsure (adaptive) | 1787 ± 20 |

## Why the rich evaluator falls short

Offline tests on 19,090 held-out positions where the player would calculate. "Lost" is the expected score given away against the best candidate, in points per 100 moves.

| Choice between the three candidates | Lost | Minutes |
| --- | --- | --- |
| Intuition's own choice | 4.55 | 0 |
| Always the first candidate | 3.62 | 0 |
| Material, 3 × 3 × 2 | 2.87 | 11.2 |
| The same plus the rich score (`p2-add`) | 2.68 | 24.8 |
| The same plus the rich score in small numbers (`p2-add10`) | 2.70 | 21.3 |

The rich score improves the choice by about a quarter, but doubles the time. In games, the same time buys more when spent on longer lines.

A smaller test (796 positions) showed where the rest is lost. Keeping the same lines and letting Stockfish score their ends cut the loss from 3.4 to 0.8. Good lines are there to be found; what is missing is accurate scoring at their ends, much of it tactical.

## Feature groups

Each row retrains `p2-add` without one group. Seconds are the typical cost of one positional score beyond its piece-square terms.

| Design | Lost | Change | Seconds per score | Values to memorise |
| --- | --- | --- | --- | --- |
| All groups | 2.65 | | 116 | 516 |
| Without mobility | 2.70 | +0.05 | 59 | 456 |
| Without threats | 2.72 | +0.06 | 103 | 496 |
| Without pawns | 2.65 | −0.00 | 102 | 486 |
| Without king safety | 2.64 | −0.02 | 100 | 494 |
| Without special cases | 2.66 | +0.00 | 108 | 502 |
| Without tempo | 2.65 | −0.00 | 116 | 514 |
| Piece-square tables only | 2.79 | +0.14 | 9 | 368 |

Only mobility and threats clearly help. The changes are too small to measure as Elo in matches of this size (a margin of 20 points), so the table gives no Elo per group.

## Held-out fit

Scored right after each candidate, without looking at replies (50,128 positions).

| Evaluator | Score loss | Ranking loss | Rank correlation | Picks the best candidate when unsure |
| --- | --- | --- | --- | --- |
| Material | 0.606 | 0.673 | 0.09 | 54% |
| PeSTO tables, mirrored | 0.598 | 0.688 | 0.14 | 48% |
| Phase 1 evaluator | 0.601 | 0.614 | 0.15 | 49% |
| Linear, tuned on game results alone | 0.572 | 0.579 | 0.20 | 51% |
| Linear, tuned on Stockfish scores | **0.566** | **0.539** | **0.22** | 52% |
| Always the first candidate | | | | **56%** |

After looking at replies and answers, the order changes: material alone picks the best candidate in 59% of unsure positions and the first candidate in 55% (19,090 positions).

## Acceptance criteria

The criteria include the changes Tycho agreed on 14 December ([ADR 0004](adr/0004-how-designs-are-compared.md)).

| Criterion | Result |
| --- | --- |
| Trains in under 1 hour on the Mac | Met: under 7 minutes for every design |
| Held-out fit beats material and PeSTO, rank correlation reported | Met |
| When unsure, and after looking at replies, picks the best candidate more often than intuition's first choice | Met (59% against 55%). Scoring right after the candidate, without replies, would not meet it (52% against 56%) |
| Beats both references at equal human time (5 hours a game) by SPRT | **Not met.** 48.5% against material (396 pairs) and 46.7% against PeSTO (240 pairs); both tests reject a 20-point gain |
| Ablation table | Partly met: loss and seconds per group. No Elo per group, because the differences are too small to measure |
| Whole numbers not significantly weaker than exact weights | Met, though the SPRT stopped at its cap of 1,500 pairs without a decision. Whole numbers scored 50.0% over 1,584 pairs, 0 ± 11 Elo, leaning towards "not weaker" |
| Manual reproduces the score on 10,000 positions | Met: no mismatches for `p2-add`, `p2-add10` and `p2-full` |
| Points at 5, 10, 30 and 60 minutes per critical move | Partly met: points at 5, 11, 17 and 23 minutes, and the rich evaluator at 44. Strength stopped rising between 17 and 23 minutes (1885 and 1884), so 30 and 60 minutes were not run |

Updating scores move by move matched full recomputation in all of 1,000,000 random sequences.

## Problems found and fixed

- **Crashing players counted as losses.** A change to the settings made calculating players crash, and their games were scored as losses. Those results were thrown out, and any crash now fails the run. No Phase 0 or Phase 1 game was affected.
- **Units.** Designs memorised in tens of centipawns returned tens, not centipawns. In two early ratings (`p2-trial-stage` with an order setting, including the 1782 ± 20 reported on the way) later candidates had to win by ten times the stated margin. The final results use the corrected code.
- **A strategy that never calculated.** The first rating of "a few long thinks" used a pattern its allowance could not cover, so it only repeated the control (1761 ± 20). It was rerun.
- **Refused connections.** On the Mac, four batches starting together opened more connections to the shared intuition model than macOS lets wait, so some players stopped. The run failed, as intended, and no such game was counted. Players now wait and try again.
- **Missing cost in Phase 1.** Its evaluator was not charged for keeping its totals up to date between critical moves, roughly half an hour a game. The new designs only count changes from the position on the board, so they avoid it.

## New cost guesses

| Step | Seconds |
| --- | --- |
| Count the squares one piece can move to | 3 |
| Look over the board for one kind of feature | 5 |
| Count out the captures on one square | 5 |

## Cost

Phase 2 used about $8.50 of Modal credit; December's total is $31.91, under the $35 stop. Matches on the Mac cost nothing.
