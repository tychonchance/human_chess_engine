"""Step 5: the calculation tree a human can afford per critical move.

A Max Calculation tree has width w (candidates proposed at each of our nodes,
replies at each of the opponent's) and depth d plies. Every internal node costs
an intuition proposal; every edge a make-and-unmake step along the line; every
leaf an evaluation, plus bookkeeping and a comparison. Leaf evaluation is
charged as the score change a move causes, since all leaves share the root.

    python -m hce.budget          # markdown tables at the configured constants
"""

from __future__ import annotations

from .config import costs_cfg

# Leaf evaluators, as counts of primitive operations per leaf (score change for
# the moves along the line, not a full evaluation).
EVALUATORS = {
    # Material only: recall the captured piece's value, add it.
    "material": {"recall_value": 1, "add_subtract": 1},
    # Tapered linear, cheap terms only (material + piece-square, about 160 weights):
    # 4 table lookups and sums per move, then phase blend (2 multiplies, 1 add, 1 divide).
    "linear-cheap": {"recall_value": 4, "add_subtract": 5, "multiply": 3},
    # Tapered linear, all ~450 weights: adds mobility, king safety, pawn structure,
    # threats; roughly 15 pattern tests and 15 lookups and sums on top.
    "linear-full": {"recall_value": 19, "add_subtract": 20, "multiply": 3, "test_pattern": 15},
    # Deutsch's 773-16-16-1 net, incremental first layer: about 3 changed inputs x 16
    # weights to recall and add, then the dense 16x16 and 16x1 layers in full
    # (272 multiplies and 272 additions), 32 clips at zero.
    "deutsch-net": {"recall_value": 48 + 272, "add_subtract": 48 + 272, "multiply": 272,
                    "compare_branch": 32},
}

SHAPES = [(3, 1), (2, 2), (3, 2), (3, 3), (3, 4), (2, 5)]  # (width, depth)


def leaf_seconds(ev: str, scale: float = 1.0) -> float:
    s = costs_cfg()["seconds"]
    ops = sum(s[op] * n for op, n in EVALUATORS[ev].items())
    return scale * (ops + s["bookkeeping"] + s["compare_branch"])


def tree_seconds(width: int, depth: int, ev: str, scale: float = 1.0) -> float:
    s = costs_cfg()["seconds"]
    internal = sum(width ** i for i in range(depth))       # nodes that need a proposal
    edges = sum(width ** i for i in range(1, depth + 1))   # moves made along lines
    leaves = width ** depth
    return scale * (internal * s["propose_candidates"] + edges * s["make_unmake_move"]) \
        + leaves * leaf_seconds(ev, scale)


def max_leaves(minutes: float, ev: str, scale: float = 1.0) -> int:
    """Largest number of leaves affordable with width-3 trees, counting the
    proposals and moves needed to reach them (a flat leaf count would flatter
    cheap evaluators)."""
    budget = minutes * 60
    best = 0
    for depth in range(1, 12):
        for width in (2, 3):
            if tree_seconds(width, depth, ev, scale) <= budget:
                best = max(best, width ** depth)
    return best


def main() -> None:
    budgets = costs_cfg()["budgets"]["minutes_per_critical_move"]
    print("Seconds per leaf (score change) by evaluator:\n")
    print("| Evaluator | per leaf | at -50% | at +50% |\n| --- | --- | --- | --- |")
    for ev in EVALUATORS:
        print(f"| {ev} | {leaf_seconds(ev):.0f} s | {leaf_seconds(ev, 0.5):.0f} s | {leaf_seconds(ev, 1.5):.0f} s |")
    print("\nMinutes for one critical move, by tree shape (width x depth, leaves):\n")
    head = "| Shape | Leaves | " + " | ".join(EVALUATORS) + " |"
    print(head + "\n|" + " --- |" * (2 + len(EVALUATORS)))
    for w, d in SHAPES:
        cells = " | ".join(f"{tree_seconds(w, d, ev) / 60:.1f}" for ev in EVALUATORS)
        print(f"| {w}x{d} | {w ** d} | {cells} |")
    print("\nLargest tree (leaves) affordable per critical move; constants at default (-50% / +50%):\n")
    print("| Evaluator | " + " | ".join(f"{m} min" for m in budgets) + " |\n|" + " --- |" * (1 + len(budgets)))
    for ev in EVALUATORS:
        cells = " | ".join(f"{max_leaves(m, ev)} ({max_leaves(m, ev, 0.5)} / {max_leaves(m, ev, 1.5)})"
                           for m in budgets)
        print(f"| {ev} | {cells} |")
    n = costs_cfg()["budgets"]["critical_moves_per_game"]
    print(f"\nAt {n} critical moves per game, the budgets are "
          + ", ".join(f"{m} min = {m * n / 60:.0f} h" for m in budgets) + " per game.")


if __name__ == "__main__":
    main()
