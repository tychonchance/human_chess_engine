# Rating measurement: depth-limited anchors and our own maximum-likelihood fit

Status: accepted by Tycho on 13 December 2026, and refined the same day by [ADR 0003](0003-measured-rating-scale.md): the spacing of the anchors is measured, not read from their labels. It refines a settled decision in CLAUDE.md.

Ratings stay anchored to Stockfish's `UCI_LimitStrength`/`UCI_Elo`, but three details differ from what CLAUDE.md implies.

1. **The scale is CCRL Blitz, not CCRL 40/4.** Stockfish's source (`search.h`, `Skill`, from the fit in official-stockfish/Stockfish PR 4341) says UCI_Elo 1320–3190 "covers CCRL Blitz Elo", fitted against the Stash engines, with about ±100 Elo of uncertainty in that mapping. Every absolute rating carries that caveat; differences (Elo gained over the intuition model) do not.
2. **Anchors are depth-limited, not clock-limited.** Stockfish turns UCI_Elo into a skill level and makes its weakened pick when the iteration at depth `1 + int(level)` finishes; deeper search never changes the move. Each anchor therefore searches to exactly that depth. This gives the calibrated strength with no dependence on clock, machine load or thermal throttling, as the cost-ledger rule requires of our own players.
3. **Margins come from our own fit, not Ordo's simulation.** Ratings are the maximum-likelihood logistic Elo fit with anchors fixed, draws as half points, and a sandwich variance clustered by colour-reversed pair (the two games share an opening). Ordo 17eec77's error simulation hangs on small samples (a simulated player with a perfect score never converges), which breaks a rating loop that re-rates after every chunk. Ordo's point estimates are kept as a cross-check and agree to within 2 Elo.

## Considered Options

- **Anchors on a 60+0.6 clock**: matches common practice, but costs about 1.5 s per anchor move even at skill 0 and makes strength depend on the machine.
- **Ordo with `-s` simulations**: the plan's original choice; dropped for the hang above.
