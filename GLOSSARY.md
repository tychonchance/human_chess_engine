# Human Chess Engine

The language of a research project that looks for the strongest chess algorithm a human can carry out in their head, as a partner to their own intuition.

## The player

**Human**:
The person who executes the algorithm: a player of a given rating with world-class memory and mental arithmetic.
_Avoid_: user, operator

**Intuition model**:
The network that stands in for the **Human**'s intuition in simulation, set to a target rating.
_Avoid_: Maia (except when naming the specific model), policy, bot

**Candidate**:
One of the 2–3 moves the **Human** proposes by intuition in a position; the algorithm only ever chooses among candidates.
_Avoid_: option, proposal

**Forcing move**:
A check, capture or promotion, which may be added to the **Candidates** because a human can list them quickly. When judging whether a position is forced, new threats to win a man or to mate count too, as in ordinary chess usage.

**Forced position**:
A position where the opponent's last move was a check, a capture or a new threat, so the player has to answer it.

**Hybrid player**:
The **Human** (or **Intuition model**) together with the **Trigger** and **Max Calculation**, playing as one.
_Avoid_: engine, system

## Deciding a move

**Critical move**:
A move on which the **Hybrid player** calculates instead of playing its intuitive choice.
_Avoid_: hard move, key move

**Trigger**:
The rule or sense that decides whether a move is a **Critical move**.
_Avoid_: detector, classifier

**Critical position**:
A position where the best legal move beats the second best by a set margin in expected score, whoever is playing. Unlike a **Critical move**, it doesn't depend on what the player does or feels.
_Avoid_: critical moment

**Hidden critical position**:
A **Critical position** where a player of that rating would probably not find the best move. It leaves out recaptures and other moves that everyone sees.

**Danger sense**:
How well a player, unaided, notices **Critical positions**. It varies between players, and decides how much a warning is worth to each.

**Attack count**:
The number of attacks of a man on an enemy man, both sides together. When material is level, a high count warns that the player is likely to go wrong.

**Max Calculation**:
The hand-executed procedure that compares the **Candidates** on a **Critical move**, by building a small tree and scoring its leaves with the **Evaluator**.
_Avoid_: search, Max Calc

**Evaluator**:
The memorised scoring rule applied to positions in **Max Calculation**.
_Avoid_: eval function, net (unless it is one)

**Judge**:
A perfect stand-in for **Max Calculation** (a deep engine) used only to measure the **Ceiling**.
_Avoid_: oracle (reserved for the oracle **Trigger**)

## Measuring

**Ceiling**:
The strength of a **Hybrid player** whose **Judge** always picks the best **Candidate**: the most any **Evaluator** could add for a given candidate set and **Trigger**.

**Control**:
A **Hybrid player** that never calculates: on a **Critical move** it plays the first **Candidate** to come to mind. A design is useful only if it beats the control.
_Avoid_: baseline (reserved for evaluators)

**Anchor**:
A strength-limited Stockfish whose nominal rating is held fixed to define the rating scale.

**Elo gained**:
A **Hybrid player**'s rating minus the **Intuition model**'s rating alone at the same setting; the headline measure, set against human-hours of calculation per game.
