# Phase 3 starts with Max's network distilled from Stockfish

Status: accepted by Tycho on 21 December 2026.

The plan began Phase 3 with a faithful copy of Max Deutsch's method, and listed Stockfish's scores as one of four kinds of label to compare. Phase 2 showed that accurate scoring at the ends of lines is what is missing: with Stockfish scoring them, the points lost per 100 choices fell from 3.4 to 0.8. Tycho therefore wants the phase to centre on distilling a network of Max's size from Stockfish's evaluations of positions and moves.

**Decisions.**

1. **Order.** Max's exact network, 773→16→16→1 with 12,640 weights, is trained first, on Stockfish's scores of positions and its ranking of candidate moves. The faithful copy follows as a small comparison that shows what his training method cost.
2. **Test.** The network is rated first with no time limit. If it does not beat both the no-calculation control (1752 ± 20) and the best material-only player with no time limit (1885 ± 20), this size is ruled out. If it does, it is rated at 5 hours a game, and work moves to making it faster by hand.
3. **Budget.** Modal spending stops at Tycho's $42.50 monthly limit, not at $35. Runs estimated above $10 still need asking first.

## Consequences

- The other axes of 3b and the leaner networks of 3c wait for the result of decision 2.
- The definitions in the plan's Phase 3 section stand unchanged. Scoring the position right after a candidate is Max's own method; looking at replies is reported separately, as the extension.

## Addendum, 21 December 2026

Decision 2 ruled out Max's size. Tycho then agreed to drop the faithful copy, and asked for the smallest network that improves play while scoring only the position after one move. "Improves" is read as beating the no-calculation control in rated play (ADR 0004); each size is also compared with material counting's 1885 and with Gate 5's target of 300 Elo over intuition alone.
