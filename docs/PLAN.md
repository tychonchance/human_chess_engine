# Human Chess Engine — Implementation Plan

Tycho Orton · snapshot exported on 6 December 2026 from the Claude Doc of the same name. Keep this file current when a decision changes; record hard-to-reverse decisions as ADRs in `docs/adr/`.

## Summary

The engine is a partner to a 1500-rated player, not a replacement: the player's intuition proposes 2–3 candidate moves, and a memorised algorithm chooses between them on critical moves. This is the "Max Chess" use Deutsch described, and the plan judges every design by the Elo it adds per hour of in-game calculation.

- **Objective 1 — the brief.** Find the algorithm that adds the most strength to a 1500 player with world-class memory and mental arithmetic, and package it as a memorisable manual.
- **Objective 2 — Deutsch's idea.** Rebuild his design and his Max Chess way of using it, then give it what he lacked and measure whether it would have reached his goal.

A simulated player stands in for the human throughout: Maia-3, a network that predicts the moves of Lichess players at a chosen rating, used as published. Main runs use 1500; runs at 2200 and 2600 test Deutsch's conjecture that a strong player using the method could threaten top players. The first experiment sets the ceiling: if a perfect judge chose among that player's top 2–3 candidates, how strong would the pair be? That number decides whether 2900 is reachable, and whether better judging or better candidates matter more.

Work runs in seven phases (0–6). Each ends with acceptance criteria and a decision gate, and every result is reproducible from a commit, a config and a seed.

## Interpretations of the brief

The plan takes the readings below; a different answer changes a config value, not the design.

| Topic | Reading taken | Why it matters |
| --- | --- | --- |
| The executing human | A 1500-rated amateur with one to two years of serious play, plus the brief's world-class memory and mental arithmetic. The exact rating is not critical; 2200 and 2600 players are also simulated. | Sets the quality of the candidates the algorithm chooses from. |
| Candidate selection | The human proposes 2–3 candidate moves by intuition. The algorithm may add forcing moves (checks, captures, threats) only if the human can list them in 30 s or less, and never generates moves from scratch. Strong players rarely miss these, so the gain is expected mainly at 1500. | Candidate recall, not evaluation, may cap strength. |
| When the algorithm runs | Only on critical moves; the human plays routine moves by intuition. Deutsch expected about 24 of 40 moves to need it. Either the human's own sense or a rule from the manual decides; a rule runs on every move, so it is charged every move and capped at 30 s. | Calculation time is budgeted per game, not per move. |
| "30 minutes evaluating a single position" | Up to 30 minutes per critical move, covering the comparison of its candidates. Results are also reported at 5, 10 and 60 minutes. | Fixes the size of the calculation tree. |
| 2900 target | Read as FIDE classical: a gain of about 1,400 points over the human alone. Engine matches give CCRL-anchored Elo, and Maia's levels are Lichess blitz ratings; FIDE figures stay approximate until games against rated humans (Phase 6). | Rating scales differ and the gaps are not well calibrated. |
| Pen, paper and a physical board | FIDE-rated play is the goal. Article 11.3.1 forbids notes and analysis on another board, so the final algorithm must run entirely in the head. Pen and paper are allowed as an intermediate trial, because few world-class memorisers are also strong players. | Determines what "competitive play" can mean. |
| Cost constants | Deutsch's own (3 s per arithmetic operation, 1 s per memory recall), calibrated by timing trials in Phase 6. | Every comparison depends on them. |
| Hardware | 2022 M2 MacBook, 16 GB, plus Modal for large runs from Phase 1 (ADR 0002). | Long local runs slow iteration. |

## Deutsch's design, as published

Deutsch designed a small neural network, executed by hand, to settle the moves that intuition alone could not. The table reconstructs it from [his write-up](https://medium.com/@maxdeutsch/my-month-long-quest-to-become-a-chess-master-from-scratch-51ff8003d3f2); it is the reference for the faithful reproduction in Phase 3.

| Element | Deutsch's design (2017) |
| --- | --- |
| Goal | Beat Magnus Carlsen, playing White, with a human-executable method; starting rating about 1100. |
| Intended use ("Max Chess") | Intuitive play plus hand-executed "Max Calculations" on critical moves. He saw himself as the first user, suggested elite players might use it occasionally, and speculated that a 2200–2600 player adopting it could threaten top players. |
| Input | 773 bits: 64 squares × 12 piece types (one-hot), plus 5 bits for side to move and castling. |
| Model | First sketch: one hidden layer of 2,048 units. Final: 773→16→16→1, 12,640 weights to memorise. |
| Data and labels | About 2,600 Carlsen games. First labels: good/bad moves from a 0.3-pawn Stockfish drop. Later labels: each position's aggregate win/loss record. |
| Training | TensorFlow classifier adapted from MNIST code. Final demo model: 1,500 games, about 50,000 positions; reported \~94% accuracy, with no test split described. |
| Move choice | Evaluate candidates and play the first that clears a threshold: about 2.5 evaluations per move, against the 10–15 options he first assumed. Openings come from preparation; about 24 of 40 moves need calculation. |
| Human cost | 3 s per arithmetic operation, 1 s per memory operation; about 36 minutes per incremental evaluation. With practice, under 10 minutes: about 60 evaluations and 10 hours per game for him, about 30 evaluations and 5 hours for a more experienced player. |
| Outcome | He played Carlsen over the board in Hamburg without using the algorithm. He estimated 500–1,000 hours would be needed versus the 34 he spent, and left open whether the approach could reach Carlsen's level. |

His 36-minute figure is consistent with the cost structure of his net. The first layer updates incrementally (32–64 additions per move), but the 16×16 second layer and the output layer need about 270 multiplications and 270 additions every time, at 3 s per operation. That dense layer, not the memorisation, is what made it slow.

Objective 2 has to separate two kinds of weakness in this design:

- **Circumstantial** — fixable with more time: 50,000 training positions, labels that mixed move quality with position quality, accuracy scored against a 70% majority class, and no playing-strength test.
- **Possibly intrinsic** — limits of the design itself: no lookahead beyond one ply, the dense-layer arithmetic, 12,640 weights to recall, and human arithmetic errors.

## Unit of account: Elo added per hour of calculation

**Worth learning:** an algorithm is recommended to a player only if it adds at least 200 Elo ([ADR 0007](adr/0007-a-200-elo-threshold.md), measured against the same player unaided, and not counting what players already do). The critical-moment algorithm is exempt: it is judged by what it adds at equal thinking time, by its accuracy, and by the time it takes to calculate, a move and over games of 20, 30, 40 and 60 moves ([ADR 0008](adr/0008-accuracy-and-time-measures.md)).

Every design is judged by how much it lifts the simulated 1500 player, against the human time it costs per game. This turns the brief's guiding principle into something a match can test.

### The human in the loop

- **Intuition model.** [Maia-3](https://github.com/CSSLab/maia3), set to a target rating, plays routine moves, and its top 2–3 moves stand in for the candidates a player at that level would consider. It is used as published, with no tuning, because the exact rating does not matter. Main runs use 1500; 2200 and 2600 test Deutsch's conjecture.
- **Critical-move trigger.** Decides when the algorithm runs. Three versions are compared: an oracle that knows where calculation changes the result (ceiling only); the human's own sense of difficulty, simulated by the intuition model's uncertainty at no cost; and a board rule from the manual (captures available, checks, an exposed king), charged on every move and capped at 30 s.
- **Max Calculation.** On a critical move the algorithm builds a small tree: the 2–3 candidates, the opponent's likely replies from the intuition model, optionally with forcing replies under the same 30-second rule, and quiet leaf positions scored by the evaluator.
- **Baseline.** The intuition model playing alone at the same rating setting. Every result is reported as Elo gained over it.

### Cost model

The tree and the evaluator log every primitive they perform; the cost model prices them. All constants live in one config file, and Phase 4 reruns the frontier with each at ±50%.

| Primitive | Example | Initial cost | Basis |
| --- | --- | --- | --- |
| Propose candidates by intuition | 2–3 moves in a position | 30 s | guess |
| List forcing moves | checks, captures, threats | 20 s | guess |
| Recall one memorised value | a piece-square entry | 1 s | Deutsch |
| Add or subtract small integers | accumulator update | 3 s | Deutsch |
| Multiply | dense-layer weight × activation | 3 s, likely more for multi-digit | Deutsch; to calibrate |
| Compare or branch | clip at zero, threshold test | 1 s | guess |
| Write or read a number on paper (held mentally in the FIDE version) | bookkeeping | 2 s | guess |
| Make or unmake a move on an analysis board (visualised in the FIDE version) | step along a line | 5 s | guess |
| Test one board pattern | "is this pawn passed?" | 2 s | guess |
| Count the squares one piece can move to | mobility | 3 s | guess (Phase 2) |
| Look over the board for one kind of feature | which pieces are in danger | 5 s | guess (Phase 2) |
| Count out the captures on one square | who wins the exchange | 5 s | guess (Phase 2) |
| Arithmetic error rate | wrong sum | 0.5% per operation | guess |

Four ledgers are kept apart:

- **Execution cost** — minutes per critical move and hours per game. Candidates share a parent position, so the algorithm charges the score change a move causes rather than a full evaluation wherever it can.
- **Memorisation cost** — values to memorise, total digits and how regular the tables are, converted to estimated learning hours.
- **Error sensitivity** — Elo lost when simulated human errors are injected at the modelled rate.
- **Mental load** — the most numbers held at once, and moves visualised without a board. FIDE-rated play allows no paper, so the final design must fit this budget as well as the time budget.

### Elo measurement

- The hybrid player (intuition model, trigger and algorithm) runs as one UCI engine with a human-time budget per game, enforced deterministically from the cost ledger.
- Ratings use Stockfish's strength-limited mode (UCI\_Elo 1320–3190) as anchors. The gaps between anchors are measured in our own matches, and only the 2900 level is held at its label, which refers to the CCRL Blitz list (ADRs 0001 and 0003). A faster fixed-node ladder is calibrated against it once and used day to day.
- Matches use a balanced opening book with colour-reversed pairs. Ratings carry 95% intervals; yes/no decisions use SPRT.
- The headline frontier is Elo gained over the baseline against human-hours per game, one curve per design. A second frontier plots Elo against memorisation load.

## System architecture

One repository holds eleven components; between experiments only the evaluator, the tree rules and the critical-move trigger change.

```mermaid
flowchart TB
  sources["Game sources<br/>Lichess games near each rating<br/>Fishtest PGNs with evals<br/>Carlsen games (replica)"] --> pipeline["Data pipeline<br/>parse, sample, dedupe<br/>Stockfish labels candidates<br/>split by game"]
  pipeline --> trainer["Trainer<br/>ranks candidate moves<br/>quantises and prunes"]
  trainer -- weights --> evaluators["Evaluators<br/>A: tapered linear, ~450 weights<br/>B: Deutsch replica, 12,640 weights<br/>B: compact learned"]
  harness["Match harness<br/>anchor ladder, SPRT<br/>baseline: intuition alone"] -- each move --> player["Simulated player<br/>Maia-3 at 1500, 2200, 2600<br/>plays routine moves<br/>proposes 2–3 candidates"]
  player -- candidates on critical moves --> maxcalc["Max Calculation<br/>tree over the candidates<br/>optional forcing replies<br/>picks the move"]
  evaluators -- scores --> maxcalc
  maxcalc -- logs operations --> cost["Cost meter<br/>minutes per critical move<br/>hours per game, errors, mental load"]
  harness -- game results --> frontier["Frontier<br/>Elo gain vs hours per game<br/>Elo vs memorisation"]
  cost --> frontier
  frontier -- lead design --> exporter["Exporter<br/>manual: tables, steps<br/>round-trip check"]
  exporter --> trials["Human trials<br/>real players' candidates<br/>timing and error rates"]
  trials -- measured costs --> cost
```

The simulated player plays routine moves and proposes candidates; Max Calculation only judges between them, and measured human costs from the trials flow back to recalibrate the cost meter.

## Phase 0 — Foundations and ceiling study

Phase 0 measures how much any algorithm could add to a 1500 player who proposes 2–3 candidates. The algorithm cannot play a move the player never considered, so candidate recall sets a hard ceiling, and that ceiling sets the targets for every later phase.

**Work**

1. Set up the environment in a Python virtual environment (`.venv`, built by `scripts/setup.sh` from pinned versions): Python 3.12, python-chess, PyTorch on Apple's MPS backend, NumPy, a pinned Stockfish release, the Maia-3 UCI engine, cutechess-cli or fastchess, and Ordo.
2. Rate the intuition model as published, playing alone at the 1500, 2200 and 2600 settings.
3. Measure candidate recall on positions from Lichess games near each rating: how often the best move, or one within 30 centipawns of it, is among the model's top 1, 2, 3 and 5 moves, with and without forcing moves added.
4. Run ceiling matches in which deep Stockfish chooses perfectly among the model's top 2 or 3 candidates:
   - On every move — the absolute ceiling for this architecture.
   - On critical moves only (about 24 of 40, as Deutsch expected), with each trigger.
   - With forcing moves added to the candidates.
   - Repeated at 2200 and 2600, to see how the ceiling moves as the player gets stronger and to test Deutsch's conjecture.
5. Estimate the calculation tree a human can afford per critical move (candidates × replies × depth) at 5, 10, 30 and 60 minutes under the initial cost model.
6. Reconstruct Turing's 1952 paper machine as a historical anchor: he executed it by hand at more than half an hour per move and lost to Alick Glennie in 29 moves.

**Acceptance criteria**

- [x] One command builds the environment and plays a 10-game smoke match on the M2 in under 10 minutes.
- [x] The intuition model playing alone is rated at the 1500, 2200 and 2600 settings, each within ±20 Elo at 95% confidence.
- [x] Candidate-recall tables cover at least 10,000 positions per rating for k = 1, 2, 3 and 5.
- [x] Every configuration in step 4 has a ceiling rating within ±30 Elo.
- [x] A table gives the affordable tree size per critical move at each time budget.
- [x] **Gate 0** is recorded (evidence in [phase0-results.md](phase0-results.md); approved by Tycho on 9 December 2026, with a 5-hour-per-game budget): the ceiling at k = 2 and 3 for each rating, compared with 2900; whether the bigger gain lies in better judging or in better candidates (a forcing-move checklist, a stronger player); and the time budget per game that later phases target.

## Phase 1 — Shared engine, data pipeline and benchmarks

Phase 1 delivers the machinery every later phase uses (brief step 1). Python is fast enough because the hybrid player's trees hold dozens of positions, not millions; a compiled hot loop is added only if match throughput falls short.

**Design decisions**, agreed with Tycho on 13 December 2026:

| Topic | Decision |
| --- | --- |
| Opponent's replies | The three moves the human's own intuition finds likeliest. Adding checks and captures is an option to test, with its time charged. |
| Scoring replies | Assume the opponent plays the best of them. Weighting by likelihood stays an option. |
| Tree | Fixed patterns the human memorises, in three sizes: small (2 candidates × 2 replies), medium (3 × 3) and large (3 × 3 × 3, adding our follow-up). Going deeper when candidates are close is tested in Phase 4. |
| Captures | Recaptures on the same square are followed before scoring. What this misses elsewhere on the board is measured. |
| Close scores | Play the intuitive move unless another candidate wins by a margin, which is tuned and may be zero. |
| Time | Only the total hours per game is a hard limit; once it is spent, the human plays by intuition. How time is divided is a factor to test: even, adaptive (more on harder choices, from the time left), or few but deep (40 minutes or more on the hardest moves). The time strategy is swappable and picks the pattern size. Strategies are compared in Phase 2 at equal total hours, alongside the trigger. |
| Reporting | Results are given at 5 hours per game and, for information only, at 2 hours. The 2-hour figure never rules a design out: the first question is whether a human can run the algorithm in a reasonable time, and real games can last 8 hours. |
| Opponent's clock | Calculation on the opponent's time is not counted. |
| Mental load | Measured, not capped. |
| Human mistakes | A switch injects arithmetic slips at a chosen rate, off by default. |
| Data | Start with 1 million Lichess positions: 60% near 1500, 20% near 2200, 20% near 2600. Add more only if held-out results still improve with data. Keep 10 million fishtest positions. |
| Compute | Large jobs may run on Modal, with their cost reported. Runs estimated at $10 or less start without asking; spending stops at the $42.50 monthly limit. |

**Work**

1. **Hybrid player.** One UCI engine wrapping the intuition model, the critical-move trigger, Max Calculation and the cost ledger, each swappable from config.
2. **Evaluator interface.** Every evaluator implements full evaluation, the score change for one move, incremental update on make and unmake, a per-term breakdown, a cost report, and export to tables and procedures.
3. **Max Calculation.** Candidate tree with configurable width and depth, forcing-move extension, quiescence at the leaves, and a final comparison of candidates. A conventional alpha-beta search is kept as a reference.
4. **Data.** Positions from Lichess games near each simulated rating, the positions such players actually reach, each with the intuition model's top candidates labelled by Stockfish at fixed depth. [fishtest\_pgns](https://huggingface.co/datasets/official-stockfish/fishtest_pgns) supplies Stockfish-annotated positions for pre-training. Deduplicate by hash; split by game.
5. **Data hygiene.** Drop fishtest mate scores from games before 2025, which the dataset flags as unreliable, and tolerate the missing check suffix on some 2024–25 castling moves.
6. **Training.** PyTorch with two targets: a score in win-probability space, and a ranking loss over each position's candidates. Streaming loaders fit in 16 GB.
7. **Benchmarks.** Match runner with the fixed-node anchor ladder, SPRT, Ordo ratings, candidate-ranking accuracy, the cost meter, and a results store keyed by commit, config hash, data hash and seed.
8. **Exporter skeleton.** Writes an evaluator out as a manual, plus an independent interpreter that evaluates positions from the manual alone.

**Acceptance criteria**

- [x] Incremental evaluation and single-move score changes equal full recomputation across 1 million random sequences, with zero mismatches. (13 December 2026: `python -m hce.check_incremental`, 3.5 million moves.)
- [x] With deep Stockfish judging the candidates, the hybrid player reproduces the Phase 0 ceiling within its interval. (13 December 2026: 2906 ± 30 on Modal over 384 games; Phase 0 gave 2909 ± 29 on the Mac.)
- [x] Same seed and budget give identical moves and costs. (13 December 2026: two runs on Modal, 36 games and 1,793 moves identical; `tests/repeat_check.py`.)
- [x] One config produces at least 1 million Lichess positions with labelled candidates and 10 million fishtest positions in under 24 hours, on the M2 or on Modal with the cost reported, with no game shared across splits. (13 December 2026: `config/data.toml`, under 6 hours on Modal including fixes and restarts, data hash 7ddcebcccfdb; no game or position in two splits.)
- [x] A 2,000-game gauntlet of the hybrid player finishes in under 3 hours, on the M2 or on Modal with the cost reported, and gives a rating within ±20 Elo at 95% confidence. (13 December 2026: 2,016 games in 53 minutes on Modal, 1708 ± 15.)
- [ ] The harness recovers a known gap: Stockfish at UCI\_Elo 1800 versus 2000 gives a gap whose 95% interval contains 200. (Not met: the gap measures 108 ± 16. Stockfish's labels are unevenly spaced, hence [ADR 0003](adr/0003-measured-rating-scale.md). See [phase1-results.md](phase1-results.md).)
- [x] The cost meter reports, for any design: parameters, memorised values and digits, operations per evaluation and per move change, tree size, minutes per critical move and hours per game. (`python -m hce.meter`.)
- [x] Every results table regenerates from raw logs. (`python -m hce.phase1`.)

## Phase 2 — Baseline A: tapered linear evaluator

Phase 2 establishes the interpretable baseline from the brief: about 450 integer weights, blended between a middlegame and an endgame score by a material-based phase. Its main job is ranking 2–3 candidates that share a parent, so many terms only need the change a move causes. The feature list is a starting hypothesis; ablations decide what stays.

Score = (middlegame × phase + endgame × (24 − phase)) / 24, where phase counts non-pawn material from 24 (opening) down to 0.

| Feature group | Weights (approx.) | Human cost per evaluation |
| --- | --- | --- |
| Material | 10 | Incremental: changes only on captures and promotions |
| Piece-square, mirrored, rank + file terms | 144 | Incremental: 2–4 lookups per move |
| Mobility, bucketed by piece type | 64 | Heavy: count squares per piece |
| Pawn structure (passed by rank, isolated, doubled, backward, connected) | 50 | Cached: recompute only after a pawn move |
| King safety (shield, storm, attackers on king zone) | 64 | Heavy: scan around both kings |
| Threats (hanging pieces, pawn attacks on pieces) | 50 | Medium |
| Piece specifics (outposts, open files, bishop pair, 7th rank) | 40 | Medium |
| Imbalance and tempo | 28 | Cheap |
| **Total** | **450** |  |

**Work**

1. Fit weights by logistic regression in win-probability space against Stockfish scores (distillation). Add a ranking loss over the player's candidates, and compare with tuning on game results alone, Texel-style.
2. Round to integers, then fine-tune with rounding in the loop.
3. Ablate each feature group: loss, Elo at equal human budget, and human-seconds saved.
4. Variants: full mirrored piece-square tables (384 weights for that group alone); with and without the heavy groups.

**Acceptance criteria**

- [x] Trains in under 1 hour on the M2 from the Phase 1 data.
- [x] Held-out fit beats material-only and a hand-tuned PeSTO-style reference, with rank correlation reported.
- [x] On held-out positions where the player feels unsure, and after looking at replies, it picks the best of the player's candidates more often than the intuition model's own first choice (ADR 0004).
- [ ] Inside the hybrid player, it beats both references at equal human time, 5 hours a game, by SPRT (α = β = 0.05; ADR 0004).
- [ ] Ablation table gives, per feature group: change in loss, change in Elo gain at 5 hours a game, and human-seconds per evaluation.
- [x] The integer version is not significantly weaker than the floating-point one (SPRT bound of 10 Elo).
- [x] The exported manual reproduces the engine's score exactly on 10,000 test positions through the independent interpreter.
- [ ] Points on the frontier exist at 5, 10, 30 and 60 minutes per critical move, for information.

## Phase 3 — Deutsch track (Objective 2)

Phase 3 answers whether Deutsch's idea would have worked with more time, and supplies Track B candidates for Objective 1. It tests the idea as he meant it to be used: intuition plays, and Max Calculations settle critical moves.

**Order of work** (agreed on 21 December 2026, [ADR 0005](adr/0005-phase-3-starts-with-distillation.md)): Max's exact network distilled from Stockfish comes first, rated with no time limit and then at 5 hours a game. The faithful copy (3a) follows as a small comparison. The rest of 3b and 3c depends on the result.

**Next steps** (agreed later on 21 December, after [the first results](phase3-results.md)): the faithful copy (3a) is dropped, because Max's method gained nothing even with a much better teacher. Then, in order: find the smallest network that beats the control while scoring only the position after one move; test Max's conjecture with 2200 and 2600 players; try up to three leaner designs that add to material counting. Objective 2 ends if none adds 10 Elo and doubling the training data does not help.

### Definitions fixed before any run

- **"Worked"** means Carlsen's level. The track ends in success if the hybrid player reaches 2900 on the anchored scale. Otherwise it ends at the approach's limit, once every reasonable architecture consistent with his approach has been tried and training has converged. Club (1800) and master (2200) levels are reported along the way.
- **Limit reached**, in measurable terms: the last three architecture ideas each failed to add 10 Elo (SPRT), and doubling training data or training time moves held-out loss by under 1%.
- **Consistent with his approach:** a learned evaluator over the board, executed by hand, judging intuitive candidates by scoring the positions they lead to. A look at the opponent's replies is reported as an extension, because he rejected tree search; deeper search belongs to Objective 1.
- **His conjecture** — that a 2200–2600 player using the method could threaten top players — holds if the hybrid player at the 2200 or 2600 setting reaches about 2750 on the anchored scale. The trend matters as much as the threshold: does the gain over intuition grow or shrink as the player gets stronger?
- **"More time"** along three separate axes: preparation (1, 3, 6 and 12 months; he estimated 500–1,000 hours), memorisation (weights learned), and calculation time per game.
- **Budgets** from his own estimates: about 60 evaluations per game at his level and about 30 for a more experienced player, at 36 and at 10 minutes per evaluation.
- **Intuition levels:** 1500 (this plan's player), 2200 and 2600 (his conjecture), and 1100, close to his own starting rating, for the faithful reproduction.

### 3a — Faithful reproduction (dropped on 21 December 2026)

1. Architecture exactly as published: 773 one-hot inputs → 16 → 16 → 1, 12,640 weights. His activation is not stated, so ReLU is the default and sigmoid a variant.
2. Both of his data recipes: about 2,600 Carlsen games with good/bad labels from a 0.3-pawn drop, and positions labelled by aggregate win/loss. Also his demo size: 1,500 games, about 50,000 positions.
3. His Max Chess loop: intuition plays routine moves; on critical moves, intuition supplies candidates and his net evaluates them in turn, playing the first above a threshold. The threshold is unpublished, so it is swept and the best kept.
4. Measure his metric (accuracy), a fair one (balanced accuracy on a held-out split), and what matters (Elo gained over intuition alone).

### 3b — More time, one axis at a time

| Axis | Levels | What it stands for |
| --- | --- | --- |
| Training positions | 50k, 500k, 5M, 50M | Preparation spent on data |
| Labels | good/bad move, win/loss tally, Stockfish distillation, candidate ranking | Learning better methods |
| Hidden width | 4, 8, 16, 32, 64 | Memorisation time |
| Calculation per critical move | threshold rule, all candidates, candidates plus replies, plus forcing moves | Time per game |
| Execution | integer weights, sparse first layer, dense second layer removed | Practice and design refinement |

The output is an Elo surface with costs, read as: the minimum preparation, memorisation and calculation time needed to reach each "worked" level.

### 3c — Steelman: compact learned evaluators

The brief asks not to assume handcrafted features are optimal. Candidates, each kept only if it moves the frontier:

- **Micro-NNUE:** 768 one-hot inputs into 4–32 accumulators, clipped, then a weighted sum. The first layer needs additions only and updates incrementally.
- **Move-change scorer:** scores only the terms a candidate move changes, since all candidates share one parent position.
- **Factorised first layer:** each weight is a piece term plus a square term, or low rank, cutting what must be memorised.
- **Mixture of piece-square tables:** a cheap rule (phase, king placement, pawn-structure class) picks one of k tables; lookups and additions only.
- **Lookups instead of multiplication:** quantise activations to a few levels so the second layer becomes table lookups.
- **Missed-candidate check:** a tiny model that flags positions where the player's candidates probably miss the best move, prompting a forcing-move check.
- **Sparse and symbolic distillation:** L1 feature selection, decision lists or small trees for terms that resist tables.

### Acceptance criteria

- [ ] The definitions above are final in this doc before any Phase 3 run starts.
- [ ] The faithful model has exactly 12,640 weights and matches his reported accuracy within 5 points, or the gap is explained.
- [ ] The faithful Max Chess player's Elo gain is measured at both of his budgets, with intuition at 1100, 1500, 2200 and 2600.
- [ ] Each axis in 3b has at least 4 levels, each with an Elo interval and a cost.
- [ ] Each weakness listed under Deutsch's design is classified circumstantial or intrinsic, citing the run that shows it.
- [ ] His conjecture is tested at 2200 and 2600: the hybrid player's Elo, its gain over intuition alone, and how that gain changes from 1500 to 2600, set against the Phase 0 ceilings.
- [ ] The best 3c evaluator enters Phase 4 with an export that round-trips exactly and a full cost profile.
- [ ] The verdict memo is published (see Definition of done).

## Phase 4 — Head-to-head comparison

**On hold since 22 December 2026** ([ADR 0006](adr/0006-critical-positions-before-phase-4.md)): no evaluator beat counting material, so there is little to compare. The critical-position algorithm (under Phase 5) comes first.

Phase 4 puts every surviving evaluator through the same hybrid player, opening book and budgets, and picks the lead architecture by its place on the frontier (brief step 4).

**Work**

1. Run the linear baseline, the best faithful Deutsch model and the best 3c evaluator inside the same hybrid player at 5, 10, 30 and 60 minutes per critical move, with each critical-move trigger.
2. Plot three frontiers: Elo gained against human-hours per game, against memorisation load, and against injected error rate.
3. Rerun the frontier with each cost constant at ±50% to check that the ranking holds.
4. Test a hybrid (linear evaluator plus a tiny learned correction) only if both tracks are on the frontier somewhere.

**Acceptance criteria**

- [ ] Every design has a frontier point at all four budgets, each within ±20 Elo at 95% confidence.
- [ ] The top two are compared head-to-head at 30 minutes per critical move by SPRT.
- [ ] The ranking is reported under the ±50% cost sensitivity runs, with any reversals named.
- [ ] **Gate 4** is recorded: the lead architecture or architectures go forward, and dominated ones are dropped with the evidence.

## Phase 5 — Human-oriented optimisation

Phase 5 cuts human effort on the lead architecture without losing strength (brief step 5). Each technique merges only if it moves the frontier: more Elo at equal human time, or equal Elo at least 10% faster, confirmed by SPRT.

| Technique | Cost it targets | Example |
| --- | --- | --- |
| Integer quantisation | Arithmetic, memorisation | 1–2 digit weights, multiples of 5 |
| Sparsity and pruning | Memorisation | Drop weights that do not move Elo |
| Incremental evaluation in search | Per-node cost | Charge the update, not a full evaluation, for hypothetical moves |
| Lazy evaluation | Per-node cost | Skip expensive terms when the material margin settles the node |
| Tree shaping | Positions per critical move | Limit replies to forcing moves beyond depth 2 |
| Trigger tuning | Critical moves per game | Calculate only where the trigger says intuition is unsure |
| Memorisation-friendly layout | Learning hours | Shared values, delta tables, regular patterns |
| Error robustness | Errors | Coarser values, cheap checksums, redundant totals |

**Critical-position algorithm** (proposed by Tycho, 21 December 2026; brought forward on 22 December, [ADR 0006](adr/0006-critical-positions-before-phase-4.md)). Top players have said that being told two or three times a game "this position is critical" would be a big advantage. This is a separate algorithm that can be run by hand on any position and predicts whether it is critical, which means either:

- the right move creates a big advantage, or
- only one move avoids becoming worse.

It differs from the triggers used so far, which ask whether the player feels unsure. The steps:

1. Label positions with Stockfish: critical when the best move beats the second best by a set margin in expected score, counting all legal moves. The first margin gave two or three such positions a game; since 24 December the number is chosen by experiment.
2. Measure the ceiling first: how much Elo does a perfect warning add at 1500, 2200 and 2600, when the player then thinks longer, or calculates only there? Phase 0's oracle trigger, which judged 20–26% of moves, kept most of the every-move ceiling.
3. Fit small rules and networks to the label, and report how many critical positions each finds, how many warnings are false, and its cost by hand on every move.
4. Test the best one in play against the player's own sense and the written rule, at equal hours.

**Acceptance criteria**

- [ ] Every merged technique has an SPRT result at equal human budget recorded against it.
- [ ] Exit target: the Phase 4 lead's Elo at 30 minutes per critical move is matched at 15 minutes or less.
- [ ] Memorisation load and mental load are reported before and after.
- [ ] The export still round-trips exactly after every merged change.
- [ ] **Gate 5 — proof of concept**, required before recruiting volunteers: in simulation, the lead design adds at least 300 Elo to the 1500 player within 5 hours of calculation per game, and still adds a significant gain with every cost constant at +50%.

## Phase 6 — Human trials and time reduction

Phase 6 starts only after Gate 5, because volunteers will need a convincing proof of concept. It replaces simulated intuition and guessed costs with measured ones, and starts the march from Deutsch's 10 hours per game toward the roughly 2 hours a player gets in a classical game (brief step 6).

**Work**

1. Write manual v1: tables to memorise, step-by-step procedures, pen-and-paper worksheets, and worked examples.
2. Candidate study: real players rated about 1500 propose candidates on the same positions as the intuition model. Compare their recall with the model's.
3. Timing study: one to three volunteers, ideally a 1500 player with trained memory or mental calculation, run Max Calculation on 20–50 critical positions. Record time per primitive and error rates.
4. Recalibrate the cost model, then rerun the Phase 4 frontier with measured constants and error rates.
5. Set game-time targets in steps — 10 hours, 5 hours, then about 2 hours per game — and feed each shortfall back into Phase 5.
6. Play disclosed games against rated human volunteers with pen and paper as the intermediate trial, then FIDE-rated games once the algorithm runs entirely in the head.

**Acceptance criteria**

- [ ] Working only from the manual, a trained person matches the engine's choice on at least 95% of 20 critical positions.
- [ ] Real players' candidate recall is measured on at least 200 positions; if it differs from the model's by more than 10 points, Gate 0 is rechecked using the measured recall.
- [ ] The calibrated cost model predicts measured time per critical move within ±25%.
- [ ] Elo under measured error rates is reported; if errors cost more than 50 Elo, error robustness becomes the top Phase 5 item.
- [ ] Critical moves are settled within 30 minutes each on 20 positions, with a dated plan to reach about 2 hours per game.
- [ ] At least 10 disclosed games against rated humans are played, with the rating estimate and its wide interval stated.

## Definition of done

The project is done when both objectives have a measured answer, not when 2900 is reached.

**Objective 1 — strongest algorithm for a 1500 player**

- [ ] Manual v1 for the lead algorithm, verified by the independent interpreter and by a human trial.
- [ ] Its Elo gain over the 1500 baseline (CCRL-anchored, 95% interval) at 5, 10, 30 and 60 minutes per critical move, with hours per game and memorisation load.
- [ ] A direct answer to the brief's question: the strongest algorithm found, the hybrid player's Elo at 30 minutes per critical move, the distance to 2900, and the binding constraint (candidate recall, judging accuracy, calculation depth, memorisation or errors).
- [ ] Every reported number regenerates from the repository.

**Objective 2 — would Deutsch's idea have worked?**

- [ ] A verdict memo with one of four conclusions, backed by the Phase 3 runs:
  - Yes, within his one month.
  - Yes, with N months of preparation and M minutes per evaluation (stating N and M).
  - Only with design changes (naming which: candidate source, lookahead, layer structure, labels).
  - No: capped below the target level at any feasible budget, with the cap and its cause.
- [ ] For each "worked" level (1800, 2200, Carlsen's level): the minimum preparation, memorisation and per-move time required, or "not reached".
- [ ] A side-by-side of his design as published, his design with modern training, and the best evaluator in his spirit, on the same frontier.

## Budget

Reaching Gate 5 should take about 15–17 weeks and 235–370 hours of MacBook time, mostly unattended overnight runs. Claude writes and tests the code; the MacBook downloads the data and runs training and matches.

| Phase | Elapsed time | MacBook compute | Main compute driver |
| --- | --- | --- | --- |
| 0 — Ceiling study | 2 weeks | 40–60 h | Matches with deep Stockfish judging candidates at three ratings |
| 1 — Engine, data, benchmarks | 3 weeks | 25–40 h | Downloading Lichess games and labelling about 1 million positions, mostly on Modal |
| 2 — Linear baseline | 2 weeks | 20–40 h | Ablation matches |
| 3 — Deutsch track | 4–6 weeks | 100–150 h | Data-scaling runs up to 50 million positions; matches at four ratings |
| 4 — Comparison | 1 week | 20–30 h | Frontier matches with ±50% cost sensitivity |
| 5 — Optimisation and Gate 5 | 3 weeks | 30–50 h | One SPRT per technique |
| 6 — Human trials | Open; starts after Gate 5 | Under 10 h | Volunteers' time and writing the manual |
| **Total to Gate 5** | **15–17 weeks** | **235–370 h** |  |

These figures were drawn up for the MacBook alone; since ADR 0002, large runs may use Modal from Phase 1. The 50-million-position run in Phase 3 is the one to watch: estimate its cost before starting it. Tycho's time: about 1–2 hours a week to start long runs and decide at each gate.

## Risks and mitigations

The largest risk is that a 1500 player's candidates rarely include the moves a 2900 player would choose; Phase 0 measures this first so the target can be reset on evidence.

| Risk | Mitigation |
| --- | --- |
| Candidate recall caps strength far below 2900 | Gate 0 measures it. Options: a forcing-move checklist, a missed-candidate check, or resetting the goal to maximum Elo gained per hour. |
| The intuition model is not a real player's intuition, and 2600 sits at the top of Maia-3's rating range | Three ratings show how sensitive results are; 2600 results are treated as indicative; Phase 6 compares with real players. |
| Good fit to Stockfish scores does not mean strong play | Every decision is made by matches, never by loss alone. |
| Training positions differ from those a 1500 player reaches | Lichess games at that level are the main source; fishtest only for pre-training. |
| CCRL-anchored, Lichess and FIDE ratings differ | Report on one anchored scale with caveats; human games in Phase 6. |
| Cost constants are guesses | ±50% sensitivity in Phase 4; calibration in Phase 6. |
| Human arithmetic errors dominate | Error injection from Phase 4; robustness techniques in Phase 5. |
| Python too slow for gauntlets | Compile only the hot loop (Numba or Rust) if Phase 1 throughput fails. |
| 16 GB memory limit | Stream PGNs; store positions as packed arrays on disk. |
| FIDE rules forbid notes and analysis boards during rated play | Fully mental execution is the target, tracked by the mental-load ledger from Phase 1; pen-and-paper games are an intermediate trial. |
| No volunteers until a proof of concept exists | Gate 5 sets the bar for recruiting. Until then cost constants stay guesses, so every headline number carries the ±50% sensitivity result. |

## Open questions

- [ ] Should the human decide which moves are critical, or the algorithm's trigger? The plan compares both. A: compare both. In reality, if the algorithm were to do it, there would need to be a cheap way for the human to run the calculations to determine it is a critical position on each move
- [ ] May the algorithm add forced moves (checks, captures, threats) to the human's candidates, or must it judge only what intuition proposes? A: only if there is a cheap (ie 30s or less of human computation) way for those to be added by the human using the algorithm. However, a strong human player should not miss these so the value of this is likely limited, experience increasing candidate moves increases the number of calculations needed (a human may see a capture and intuitively judge it to be bad)
- [ ] For Objective 2, is "worked" judged against his goal (Carlsen's level) or a lower bar such as master? The plan reports all three levels. A: worked is Carlsen’s level but I am mainly interested in understanding the limits of his approach so I suppose the acceptance criteria is when either it hits 2900 ELO (clear evidence it worked) or performance improvements cease to be made (ie all reasonable model architecture ideas that are consistent with his approach have been tried, and model training converges)
- [ ] After 2200 and 2600, which further ratings are worth simulating? A: let’s leave  it at these for now
- [ ] Are volunteers available for candidate and timing trials, and could a short session happen as early as Phase 2? A: no volunteers yet. Human trials are likely to require strong POC.
- [ ] Which venue counts as "competitive play": FIDE-rated (fully mental) or disclosed games with pen and paper? A: fide rated is competitive play. The pen and paper version is permitted as an intermediate trial since the number of world class memorisers who are also strong chess players is small
- [ ] Is Python acceptable as the main language, with a compiled hot loop only if needed? A: yes
- [ ] What developer time and compute budget does each phase have, and is cloud training allowed after Phase 5? A: suggest appropriate budgets for each phase. I will run this on my MacBook. Cloud training is permitted after phase 5 and we can discuss using it earlier if training time becomes a barrier

## Sources

- [My month-long quest to become a chess master from scratch](https://medium.com/@maxdeutsch/my-month-long-quest-to-become-a-chess-master-from-scratch-51ff8003d3f2) — Max Deutsch, Medium
- [official-stockfish/fishtest\_pgns](https://huggingface.co/datasets/official-stockfish/fishtest_pgns) — Hugging Face dataset card
- [UCI & Commands](https://official-stockfish.github.io/docs/stockfish-wiki/UCI-&-Commands.html) — Stockfish documentation (UCI\_Elo calibration, `go nodes`, `eval`)
- [FIDE Laws of Chess, Article 11](https://rcc.fide.com/?p=872) — FIDE Rules Commission
- [Reconstructing Turing's "Paper Machine"](https://en.chessbase.com/post/reconstructing-turing-s-paper-machine) — Frederic Friedel and Garry Kasparov, ChessBase
- [maia-chess](https://github.com/CSSLab/maia-chess) — CSSLab, GitHub (models, training data, nodes = 1 usage)
- [Introducing Maia, a human-like neural network chess engine](https://lichess.org/blog/X9PUixUAANCqFRSh/introducing-maia-a-human-like-neural-network-chess-engine) — Maia team, Lichess blog
- [maia3](https://github.com/CSSLab/maia3) — CSSLab, GitHub (UCI engine, Elo options, model sizes)
- [Chessformer: A Unified Architecture for Chess Modeling](https://arxiv.org/html/2605.19091) — Maia-3 paper (rating bins 600–2600, Lichess blitz training data)
