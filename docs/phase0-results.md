# Phase 0 results and Gate 0

Measured 6–9 December 2026 on the M2, branch `phase0/foundations`. All ratings are on Stockfish's UCI_Elo scale (CCRL Blitz, see ADR 0001) with 95% margins; "gain" is over the intuition model alone at the same setting. These ratings take the anchors' labels at face value. Since ADR 0003, ratings use the measured gaps between anchors instead; `python -m hce.phase1` prints every Phase 0 rating on both scales. Every table regenerates from raw logs:

```bash
python -m hce.phase0 report     # ratings and ceilings
python -m hce.recall report     # candidate recall
python -m hce.budget            # affordable tree
python -m hce.phase0 turing     # Turing's paper machine
```

## Acceptance criteria

| Criterion | Result |
| --- | --- |
| One command builds the environment and plays a 10-game smoke match in under 10 minutes | Met: `scripts/setup.sh --smoke`, 1.2 min |
| Intuition model alone rated at 1500, 2200, 2600 within ±20 | Met: ±20 each, about 1,000 games each |
| Candidate recall on at least 10,000 positions per rating, k = 1, 2, 3, 5 | Met: 10,000 Lichess positions per rating |
| Every ceiling configuration within ±30 | Met: 21 configurations, ±28 to ±30 |
| Affordable tree size per critical move at each budget | Met: table below |

## The intuition model alone

| Maia-3 setting | Rating | Games |
| --- | --- | --- |
| 1500 | 1409 ± 20 | 1,080 |
| 2200 | 1653 ± 20 | 1,008 |
| 2600 | 1907 ± 20 | 1,104 |

Maia-3's settings are Lichess blitz ratings. On this scale the 2600 setting plays at about 1900, so the "strong player" runs test a 1650–1900 player, not a 2600 one.

## Ceilings: a perfect judge on every move

The judge is Stockfish 19 at 1 million nodes, choosing among the candidates.

| Candidates | 1500 | 2200 | 2600 |
| --- | --- | --- | --- |
| Top 2 | 2533 (+1125) | 2773 (+1121) | 2913 (+1006) |
| Top 2 + forcing moves | 2645 (+1236) | 2849 (+1196) | 2939 (+1032) |
| Top 3 | **2909 (+1500)** | 3061 (+1408) | 3140 (+1232) |
| Top 3 + forcing moves | 2899 (+1491) | 3086 (+1433) | 3136 (+1228) |

## Ceilings: judging only critical moves (top 3)

| Trigger | 1500 | 2200 | 2600 | Share of moves judged |
| --- | --- | --- | --- | --- |
| Every move | 2909 | 3061 | 3140 | 100% |
| Oracle (judges only where it changes the result by over 2%) | 2787 (+1378) | 2956 (+1303) | 3050 (+1142) | 20–26% |
| Own sense (top move under 63% likely) | 2400 (+991) | 2621 (+968) | 2656 (+749) | 56–60% |
| Board rule from the manual | 2221 (+812) | 2609 (+957) | 2699 (+792) | 63–64% |

## Candidate recall

Share of positions whose top-k holds a move within 30 cp of Stockfish's best (and mean centipawn loss of the best candidate).

| Rating | k = 1 | k = 2 | k = 3 | k = 5 | k = 3 + forcing |
| --- | --- | --- | --- | --- | --- |
| 1500 | 64% (76) | 79% (37) | 86% (24) | 92% (15) | 87% (21) |
| 2200 | 70% (55) | 84% (25) | 89% (17) | 94% (11) | 91% (14) |
| 2600 | 73% (50) | 87% (21) | 92% (14) | 96% (8) | 93% (12) |

## Affordable tree per critical move

Largest tree (leaves), counting the proposals and moves needed to reach them; constants at default (−50% / +50%).

| Evaluator | 5 min | 10 min | 30 min | 60 min |
| --- | --- | --- | --- | --- |
| Material only | 9 (9 / 4) | 9 (27 / 9) | 32 (81 / 27) | 81 (243 / 81) |
| Linear, cheap terms (~160 weights) | 4 (9 / 3) | 9 (16 / 4) | 27 (32 / 16) | 32 (81 / 32) |
| Linear, all ~450 weights | 2 (3 / 0) | 3 (4 / 2) | 9 (16 / 4) | 16 (32 / 9) |
| Deutsch's 773-16-16-1 net | 0 | 0 | 0 | 0 (3 / 0) |

The cost model charges Deutsch's net about 35 minutes per evaluation, matching his own 36-minute estimate. At 24 critical moves per game, 5, 10, 30 and 60 minutes per move are 2, 4, 12 and 24 hours per game.

## Historical anchor

Turing's paper machine (our reconstruction of his published rules) rates 1268 ± 54, against 1219 ± 52 for Maia-3 at its 1100 setting. The reconstruction reads his rules generously and runs without error, so treat it as an upper bound on the machine he executed by hand.

## Gate 0 findings

1. **2900 is reachable in principle, but only just, and only with a perfect judge on every move.** The 1500 player's top 3 candidates support 2909 ± 29; with only 2 candidates the ceiling is 2533. Stronger players raise the ceiling (3061 and 3140) but add less over their own play.
2. **Judging matters far more than candidates.** A perfect judge over the top 3 adds 1,500 Elo at 1500; better candidates add less: the third candidate is worth about 375 Elo, forcing moves about 110 with two candidates and nothing with three, and a stronger player (1500 to 2200 setting) adds about 150 to the ceiling. Candidate recall is already high (86% within 30 cp at k = 3).
3. **When to calculate is the second lever.** An oracle that judges only a quarter of moves keeps all but about 120 Elo of the ceiling, so most of the value sits in few moves. The realistic triggers judge 60% of moves yet lose 500–700 Elo against the every-move ceiling at 1500. The player's own sense beats the board rule at 1500 (2400 against 2221) and ties at 2200; the rule is slightly ahead at 2600.
4. **Time budget for later phases: about 5 hours per game**, the Gate 5 budget: roughly 24 critical moves at 12–13 minutes each, which affords a 9-leaf tree (3 candidates × 3 replies) with a cheap linear evaluator, or 3 leaves with the full one. Deutsch's net cannot compare even two candidates inside 60 minutes, so Objective 2 will need a cheaper network or far more time.

## Caveats

- Ratings are on Stockfish's UCI_Elo scale (CCRL Blitz), not FIDE classical; 2900 here is not 2900 FIDE.
- The judge is perfect only up to Stockfish at 1 million nodes; above 3000 the ratings rest mainly on the 3100–3190 anchors.
- Maia-3 is a simulated human; its candidates and its uncertainty may differ from a real player's (Phase 6).
