# How designs are compared: a no-calculation control and 5 hours a game

Status: accepted by Tycho on 14 December 2026.

Phase 2 added a control that never calculates: on critical moves it plays the first move that comes to mind. It rates 1752 ± 20, against 1448 ± 20 for intuition alone and 1715 ± 20 for Phase 1's evaluator. A gain over intuition alone therefore does not show that calculating helps.

**Decisions.**

1. Every design is reported against both intuition alone and the control. A design is called useful only if it beats the control.
2. Phase 2 compares designs at 5 hours of calculation a game, not at 30 minutes per critical move, which would take over 12 hours a game. Results at 5, 10, 30 and 60 minutes per critical move are for information.
3. Phase 2's test of choosing better than intuition uses positions where the player feels unsure (top move under 63% likely), and judges the design after it has looked at replies, as it does in play. Defining critical as "intuition chose badly" would let any evaluator win by definition.

## Consequences

- Gate 5 stays as written: at least 300 Elo over the 1500 player. The control alone already gains 304 ± 28, so passing Gate 5 no longer shows that the calculation helps; decision 1 covers that.
- Criteria in Phases 4 and 5 that name 30 minutes per critical move are unchanged until Tycho decides otherwise.
