# Phase 1 results

Measured on 13 December 2026, branch `phase1/engine`. Ratings use the measured scale of [ADR 0003](adr/0003-measured-rating-scale.md), with 95% margins that leave out the scale's own uncertainty. The tables regenerate from raw logs with `python -m hce.phase1`.

## Summary

The shared engine, data pipeline and benchmarks work. Seven of the eight acceptance criteria are met; the known-gap check failed and led to the new rating scale. The first trained evaluator lifts the simulated 1500 player from 1448 ± 20 to 1708 ± 15, about 260 points, for 3.5 hours of calculation a game.

> **Correction, 14 December 2026.** Phase 2 added a control player that plays the first move to come to mind on critical moves and never calculates. It rates 1752 ± 20, at least as high as this evaluator. The gain reported below therefore shows the value of preferring likelier moves, not of the calculation. See [phase2-results.md](phase2-results.md).

## Acceptance criteria

| Criterion | Result |
| --- | --- |
| Incremental scores equal full recomputation over 1 million sequences | Met: no mismatches |
| Reproduces the Phase 0 ceiling | Met: 2915 ± 32 on Modal, 2920 ± 31 on the Mac |
| Same seed and budget give identical moves and costs | Met: 36 games and 1,793 moves identical in two Modal runs |
| Data from one config in under 24 hours, no game shared across splits | Met: 1 million Lichess and 10 million fishtest positions in under 6 hours, restarts included |
| 2,000-game gauntlet in under 3 hours, within ±20 | Met: 2,016 games in 53 minutes, ±15, about $3 |
| Recovers the 200-point gap between Stockfish 1800 and 2000 | **Not met:** it measures 108 ± 16 |
| Cost meter reports every item for any design | Met: `python -m hce.meter` |
| Every table regenerates from raw logs | Met: `python -m hce.phase1` |

The gap fails because Stockfish's labels are unevenly spaced, not because the harness is inconsistent: leaving that match out, all other games predict a gap of 121 ± 17, which agrees with the direct 108 ± 16.

## First evaluator in play

Tapered piece-square tables, own-sense trigger (top move under 63% likely), three candidates, adaptive time strategy, 5-hour limit, 2,016 games.

| Measure | Value |
| --- | --- |
| Rating | 1708 ± 15 |
| Gain over intuition alone | about 260 |
| Calculation per game | 3.5 hours on average, 4.8 at most |
| Calculated moves per game | 25.5 of 49 |
| Time per calculated move | 8.2 minutes on average, 36 at most |
| Memorised | 368 values, 1,005 digits |
| Most numbers held at once | 20 typically (median), 40 at worst |
| Most plies visualised | 10 |

A perfect judge on the same critical moves reaches 2272, a gain of 824, so better judging has about 560 points left to win with this trigger and these candidates.

Scored without looking at replies, the evaluator picks a move within 10 centipawns of the best candidate in 54% of held-out positions; the intuition model's own first choice does so in 66%. Its gain in play therefore depends on Max Calculation's look at the replies. No setting has been tuned for match play.

### Planned cost

| Evaluator | Values to memorise | Digits | Running totals | Minutes per full evaluation |
| --- | --- | --- | --- | --- |
| material | 5 | 15 | 1 | 2.0 |
| tapered-p1 | 368 | 1005 | 3 | 6.1 |

| Pattern | Positions scored | Minutes per critical move (constants −50% to +50%) | Hours per game at 34 critical moves |
| --- | --- | --- | --- |
| small | 4 | 4.6 (2.3 to 6.9) | 2.6 (1.3 to 3.9) |
| medium | 9 | 8.4 (4.2 to 12.7) | 4.8 (2.4 to 7.2) |
| large | 27 | 26.9 (13.4 to 40.4) | 15.2 (7.6 to 22.9) |

## Anchor spacing

| Anchors | On the label | Measured | Games |
| --- | --- | --- | --- |
| 1320 vs 1400 | 80 | 44 ± 15 | 2000 |
| 1320 vs 1500 | 180 | 229 ± 26 | 1000 |
| 1400 vs 1500 | 100 | 189 ± 17 | 2000 |
| 1500 vs 1700 | 200 | 169 ± 23 | 1000 |
| 1500 vs 1600 | 100 | 131 ± 16 | 2000 |
| 1600 vs 1700 | 100 | 28 ± 15 | 2000 |
| 1700 vs 1800 | 100 | 111 ± 15 | 2000 |
| 1700 vs 1900 | 200 | 121 ± 22 | 1000 |
| 1800 vs 1900 | 100 | 21 ± 15 | 2000 |
| 1900 vs 2000 | 100 | 107 ± 15 | 2000 |
| 1900 vs 2100 | 200 | 122 ± 22 | 1000 |
| 2000 vs 2100 | 100 | 19 ± 14 | 2000 |
| 2100 vs 2200 | 100 | 115 ± 15 | 2000 |
| 2100 vs 2300 | 200 | 124 ± 21 | 1000 |
| 2200 vs 2300 | 100 | 26 ± 14 | 2000 |
| 2300 vs 2400 | 100 | 117 ± 14 | 2000 |
| 2300 vs 2500 | 200 | 148 ± 21 | 1000 |
| 2400 vs 2500 | 100 | 36 ± 13 | 2000 |
| 2500 vs 2600 | 100 | 151 ± 21 | 1000 |
| 2500 vs 2700 | 200 | 291 ± 25 | 1000 |
| 2600 vs 2700 | 100 | 141 ± 20 | 1000 |
| 2700 vs 2900 | 200 | 324 ± 34 | 500 |
| 2700 vs 2800 | 100 | 201 ± 21 | 1000 |
| 2800 vs 2900 | 100 | 116 ± 17 | 1000 |
| 2900 vs 3000 | 100 | 163 ± 26 | 400 |
| 2900 vs 3100 | 200 | 289 ± 28 | 500 |
| 3000 vs 3100 | 100 | 134 ± 25 | 400 |
| 3100 vs 3190 | 90 | 49 ± 39 | 100 |
| 1320 vs 1320 (fixed depth vs 10+0.1) | 0 | 88 ± 28 | 600 |
| 1800 vs 2000 (10+0.1 vs 10+0.1) | 200 | 65 ± 26 | 600 |
| 1800 vs 1800 (fixed depth vs 10+0.1) | 0 | 168 ± 29 | 600 |
| 1800 vs 1800 (fixed depth vs 60+0.6) | 0 | 163 ± 43 | 300 |
| 2300 vs 2300 (fixed depth vs 10+0.1) | 0 | 144 ± 27 | 600 |
| 2600 vs 2800 (10+0.1 vs 10+0.1) | 200 | 246 ± 29 | 600 |
| 2900 vs 2900 (fixed depth vs 60+0.6) | 0 | 27 ± 33 | 300 |
| 2900 vs 2900 (fixed depth vs 10+0.1) | 0 | -22 ± 22 | 600 |

| Label | Measured rating |
| --- | --- |
| 1320 | 1393 |
| 1400 | 1436 |
| 1500 | 1624 |
| 1600 | 1756 |
| 1700 | 1786 |
| 1800 | 1895 |
| 1900 | 1908 |
| 2000 | 2009 |
| 2100 | 2029 |
| 2200 | 2139 |
| 2300 | 2160 |
| 2400 | 2275 |
| 2500 | 2309 |
| 2600 | 2462 |
| 2700 | 2593 |
| 2800 | 2786 |
| 2900 | 2900 |
| 3000 | 3030 |
| 3100 | 3166 |
| 3190 | 3214 |

## Phase 0 on both scales

| Player | Rating by labels | Gain | Rating by measured spacing | Gain |
| --- | --- | --- | --- | --- |
| hyb-maia1500-k2-every | 2533 | +1125 | 2369 | +921 |
| hyb-maia1500-k2-every-forcing | 2645 | +1236 | 2526 | +1078 |
| hyb-maia1500-k3-every | 2909 | +1500 | 2920 | +1472 |
| hyb-maia1500-k3-every-forcing | 2899 | +1491 | 2899 | +1451 |
| hyb-maia1500-k3-oracle-t0.02 | 2787 | +1378 | 2768 | +1320 |
| hyb-maia1500-k3-policy-t0.63 | 2400 | +991 | 2272 | +824 |
| hyb-maia1500-k3-rule | 2221 | +812 | 2153 | +705 |
| hyb-maia2200-k2-every | 2773 | +1121 | 2732 | +959 |
| hyb-maia2200-k2-every-forcing | 2849 | +1196 | 2841 | +1068 |
| hyb-maia2200-k3-every | 3061 | +1408 | 3111 | +1338 |
| hyb-maia2200-k3-every-forcing | 3086 | +1433 | 3145 | +1372 |
| hyb-maia2200-k3-oracle-t0.02 | 2956 | +1303 | 2965 | +1192 |
| hyb-maia2200-k3-policy-t0.63 | 2621 | +968 | 2503 | +730 |
| hyb-maia2200-k3-rule | 2609 | +957 | 2488 | +715 |
| hyb-maia2600-k2-every | 2913 | +1006 | 2923 | +1011 |
| hyb-maia2600-k2-every-forcing | 2939 | +1032 | 2955 | +1043 |
| hyb-maia2600-k3-every | 3140 | +1232 | 3187 | +1275 |
| hyb-maia2600-k3-every-forcing | 3136 | +1228 | 3193 | +1281 |
| hyb-maia2600-k3-oracle-t0.02 | 3050 | +1142 | 3102 | +1190 |
| hyb-maia2600-k3-policy-t0.63 | 2656 | +749 | 2554 | +642 |
| hyb-maia2600-k3-rule | 2699 | +792 | 2610 | +698 |
| maia1500 | 1409 |  | 1448 |  |
| maia2200 | 1653 |  | 1773 |  |
| maia2600 | 1907 |  | 1912 |  |

## Fixed-node ladder

| Nodes per move | Rating | Rating by labels | Games |
| --- | --- | --- | --- |
| 1 | 1940 ± 20 | 1879 | 1200 |
| 10 | 1980 ± 19 | 1970 | 1150 |
| 30 | 1956 ± 18 | 1920 | 1400 |
| 100 | 2051 ± 19 | 2098 | 1350 |
| 300 | 2196 ± 19 | 2275 | 1350 |
| 1,000 | 2496 ± 20 | 2621 | 1050 |
| 3,000 | 2881 ± 20 | 2880 | 850 |
| 10,000 | 3127 ± 19 | 3072 | 600 |
| 30,000 | 3247 ± 25 | 3221 | 400 |

## Problems found and fixed

- **Two chess libraries.** The lock file installed two versions of the same module, and the Mac and Modal ran different ones. The perfect judge then treated most winning moves as equal on Modal and rated about 100 points low. One version is now pinned, with a test. Phase 0 ran only on the Mac and is unaffected.
- **Endless search.** One position kept Stockfish searching at depth 14 without end. Label searches now also stop at 50 million nodes.
- **Hidden failures.** The Modal driver did not report a failed job until all others had finished. It now does so at once.

## Cost

Modal usage was $23.48 for the month at the end of Phase 1, all covered by credits.
