# Objective 2: likely criticisms and our replies

For Tycho, 22 December 2026, ahead of a paper. It covers the [draft verdict](objective2-verdict.md). "Lost" is expected score given away, in points per 100 choices, on held-out positions where the player feels unsure. `python -m hce.one_move` regenerates the new figures.

As a rough guide, 0.78 points less lost was worth 87 Elo in matches (material over 3 × 3 × 2 lines against the control), so 0.1 points is about 11 Elo. Figures marked "est." start from that rate and are not match results.

**Corrected on 24 December:** that rate is too low for gains over the player's own move. Moving from the player's own move to the favourite cuts the loss by 0.93 and was worth 304 Elo in matches, which is about 33 Elo per 0.1 points. Estimates for gains over the own move are therefore given as a range from both rates.

## Serious: these need an experiment

### 1. The control is stronger than a real 1500 player's first thought

*"The control plays Maia's most likely move. That is the favourite of a crowd of 1500 players, not the first thought of one. You show Max's method doesn't beat the crowd, which nobody has in their head."*

This is the strongest criticism, and it is partly right. The control rates 304 above intuition alone, only from always taking the crowd's favourite. If the player instead starts from a move drawn from the model's own odds, and the network overrules it when another candidate scores clearly better:

| Evaluator, one move ahead (1500, 19,090 positions) | Gain over the crowd's favourite | Gain over the player's own move | Est. Elo over own move |
| --- | --- | --- | --- |
| Max's size, as rated in matches | -0.03 ± 0.05 | 0.15 ± 0.08 | 16 to 50 |
| Max's size, best training for this use | -0.08 ± 0.07 | 0.20 ± 0.08 | 22 to 65 |
| 64 first-layer units | -0.01 ± 0.08 | 0.28 ± 0.08 | 31 to 90 |
| 256 | 0.11 ± 0.09 | 0.52 ± 0.09 | 58 to 170 |
| 1,024 | 0.07 ± 0.11 | 0.60 ± 0.10 | 66 to 195 |
| Counting material, winning captures played out | 0.05 ± 0.10 | 0.47 ± 0.08 | 51 to 150 |

So "adds nothing" is true against the control, but against the player's own move Max's method probably adds a little. The verdict survives: perhaps 20 to 65 Elo for 39 hours a game is far from 2900, and counting material does better in minutes. At the 2200 and 2600 settings no network shows a clear gain on either comparison.

**Proposed experiment A:** rate the player who starts from their own move, with networks of 16, 64 and 256 units and with material. This also gives a fairer answer to the question of the smallest useful network.

### 2. Failing to find a gain is not showing there is none

*"Your ratings are ± 20, so the difference between Max's method and the control is 0 ± 28. A 25-point gain would be invisible. The size search used 2,000 to 5,000 positions."*

Right on both counts. On all 19,090 positions the 256-unit network does beat the control by a small margin (0.11 ± 0.09, est. 12 Elo), though it is one of four sizes tried. **The earlier statement that no size passes was wrong as put:** the test was too small to tell. No size has been played in matches.

**Proposed experiment B:** play Max's method directly against the control, and the 256-unit network directly against the control, about 1,500 pairs of games each. That narrows the margin to about ± 11.

### 3. The conjecture was about 2200 to 2600 players, and none was tested

*"Maia's 2200 and 2600 settings are blitz ratings on Lichess. On your own scale they play at 1773 and 1912."*

Right. The verdict says so, but a caveat doesn't test the claim. The trend supports us: the gain over the control is 0, -8 and -12 as the player gets stronger (each ± 28).

**Proposed experiment C:** find a human-like player who really plays at 2200 or more on our scale. The first candidate is the 2600 setting playing its favourite on every move. Then repeat the test.

### 4. One training run per network

*"Another seed or better training might change the result. Your larger networks were short of data."*

Partly right. The 256-unit network improved from 4.28 to 4.15 when it was given 9 million more moves, so its size is not yet fully tested. A related weakness is in our own stopping rule. Doubling the data moved held-out loss by about 0.5%, but the choices themselves improved by about 3% (4.77 to 4.63 lost, best score, no order rule). We tested doubling the data, not doubling the training time on its own.

**Proposed experiment D:** three seeds for Max's size with double the training time, and the 256-unit network with twice the scored moves. This runs on the Mac at no cost, over about two nights.

## Moderate: a written reply is probably enough

### 5. You didn't rebuild his published version

He trained on about 50,000 positions from Carlsen's games, labelled by results. Ours has the same shape and the same use, with Stockfish's scores on about 200 times as many positions. There is no reason to expect the weaker teacher to do better, and his reported 94% accuracy had no separate test set. We should call ours "his architecture and method with a better teacher", never "his model".

### 6. You didn't use his rule for choosing a move

He plays the first candidate that clears a threshold. We play the best of three, where later candidates must beat the first by a margin. We have now tested his rule too: the best threshold for his network loses 3.64 against the control's 3.62, even when chosen on the test positions themselves. The threshold that works best is so low that it nearly always accepts the first candidate.

### 7. The leaner designs were one idea at three sizes

A fair point about the phrase "three architecture ideas". Two of the three were the same design at 4 and 16 units. Phase 2 also tested linear evaluators, which are his network without the dense layers, and they failed against material too. The paper should list every evaluator tried and claim only that none beat material, not that every design was exhausted.

### 8. The leaner designs were matched against longer lines, not the same lines

True, and deliberate: the question is what to do with the time, and the opponent took less of it than any of them. We should also say that on the same lines a network does help: 34 ± 28 Elo for Max's network over 3 × 3 × 2.

### 9. A simulated player is not a human

Our simulated player never miscalculates, never forgets one of 21,000 digits and never tires. All of that favours Max's method, so a real player would probably do worse. Two things cut the other way: a person might learn from doing the calculations, and might combine the score with their own judgement. We can't test those without volunteers.

### 10. Networks can play well without search

*"DeepMind reached 2895 in Lichess blitz with no search."* [Ruoss et al. (2024)](https://arxiv.org/abs/2402.04494) used 270 million parameters, over 20,000 times Max's. They also found that strength grows with size. This agrees with our result that Stockfish's own network, with no search, loses 2.56 against the control's 3.62. The limit is size a person can hold, not principle. The paper should cite it.

### 11. The Stockfish comparison includes some search

A position in check has no static score, so those get a one-move search. Leaving out every position where a candidate gives check barely changes the result: the gain is 0.95 ± 0.13 instead of 1.06 ± 0.12.

## Minor: state in the methods

- **Different capture handling.** The 1500 match played out winning captures before scoring. The 2200 and 2600 matches scored the raw position, as Max described. Experiments A to C should use one setting. Offline the two gave similar results.
- **Rating scale.** Ratings come from games against limited-strength Stockfish and are pinned at 2900. They are not FIDE ratings, and "Carlsen's level" is an approximation.
- **The 1500 setting plays at 1448** on our scale, and its Elo label is for blitz.
- **Castling rights** were inferred in training, which touches 64 of 12,640 weights.
- **Unlimited time** was allowed in the main tests, so the cost guesses can't have caused the failure.

## Cost of the experiments

| Experiment | Where | Estimate |
| --- | --- | --- |
| A. Player starts from their own move, five ratings | Modal | $1.50 |
| B. Two direct matches of 1,500 pairs | Modal | $3 to $4 |
| C. A truly stronger player, three or four ratings | Modal | $1 to $1.50 |
| D. Seeds, training time and data | Mac | Free, two nights |

A to C come to $5.50 to $7, and $7.25 is left in December's limit. January's limit is fresh.
