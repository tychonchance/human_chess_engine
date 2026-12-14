# Measured rating scale: anchor spacing from games, pinned at 2900

Status: accepted by Tycho on 13 December 2026. It refines ADR 0001.

ADR 0001 takes the labels of Stockfish's UCI_Elo anchors at face value. Phase 1's benchmark of a known gap failed: the 1800 and 2000 anchors are 108 ± 16 Elo apart, not 200. Neighbouring anchors were then played against each other, 500 to 1,000 games each (`python -m hce.anchors`). Steps of 200 on the label measure from 121 to 324. Steps of 100 alternate between about 25 and 115 in the middle of the range, because an anchor's depth rises in whole steps while its label rises smoothly. Ratings are therefore played only against measured anchors. The labels were fitted in January 2023 to an older Stockfish, and their spacing has drifted since.

ADR 0001 also says that limiting an anchor's depth gives its calibrated strength. That holds at 2900, where fixed-depth and clocked anchors are equal (−22 ± 22 at 10+0.1, 27 ± 33 at 60+0.6). Lower down it does not: clocked anchors are stronger by 88 ± 28 at 1320, 168 ± 29 at 1800 and 144 ± 27 at 2300. On a clock the spacing is uneven too (65 ± 26 from 1800 to 2000), so going back to clocks would not repair the scale.

**Decision.** Anchors keep their fixed depth, which makes results independent of the machine. Ratings come from one joint fit of every game, with the anchors' ratings left free and only sf2900 held at 2900. The fitted values are frozen in `config/anchors.toml`, so that a rating does not shift whenever more games are played; `python -m hce.anchors freeze` renews them. That is the level Objective 2 is judged at, and the one where the label survives the clock test. Elo gains, the project's metric, then depend on games alone.

## Consequences

- Phase 0's conclusions stand: the top-3 ceiling at 1500 is 2920 ± 31 instead of 2909. Gains that end in the middle of the scale shrink, such as the own-sense trigger's at 1500, from 991 to 824, because the labels there are too far apart.
- Ratings far from 2900 carry a wider margin, because it adds up along the chain of anchors (±43 at the lowest anchor, after 29,000 more games between neighbours). Comparing two designs directly, by SPRT, avoids that.
- Reports give both figures until Phase 2 ends, so Phase 0's published numbers remain traceable.

## Considered options

- **Keep the labels.** Simple, but a design's gain would depend on where on the scale it falls: up to 40% overstated between 1700 and 2300, and understated above 2500.
- **Anchors on a clock.** Closer to how the labels were made, but slower, dependent on the machine and just as uneven.
- **Stash engines of known CCRL rating as anchors.** The source of Stockfish's own labels. It would improve the absolute level, at the cost of another pinned engine family, and can be added later without changing the method.
