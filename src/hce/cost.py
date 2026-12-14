"""The cost ledger: every primitive a human performs, priced from config/costs.toml.

Search budgets are enforced from this ledger, never from the wall clock, so a
result does not depend on the machine.
"""

from __future__ import annotations

from collections import Counter

from .config import costs_cfg


class OutOfTime(Exception):
    """The game's time budget ran out in the middle of a calculation."""


def price(ops: Counter, scale: float = 1.0) -> float:
    s = costs_cfg()["seconds"]
    return scale * sum(s[op] * n for op, n in ops.items())


class Ledger:
    """Primitives performed, their price, and the mental load they imply."""

    def __init__(self, limit: float | None = None, scale: float = 1.0):
        self.ops: Counter = Counter()
        self.limit, self.scale = limit, scale
        self.seconds = 0.0
        self.max_held = 0         # most numbers held in the head at once
        self.max_visualised = 0   # deepest line seen without a board, in plies

    def price_of(self, op: str) -> float:
        return price(Counter({op: 1}), self.scale)

    def charge(self, ops: Counter | dict) -> None:
        self._spend(price(ops, self.scale))
        self.ops.update(ops)

    def charge_seconds(self, seconds: float) -> None:
        """A cost already in seconds at the configured constants, e.g. a trigger's."""
        self._spend(seconds * self.scale)

    def _spend(self, cost: float) -> None:
        if self.limit is not None and self.seconds + cost > self.limit:
            self.seconds = self.limit
            raise OutOfTime
        self.seconds += cost

    def holds(self, numbers: int, plies: int) -> None:
        self.max_held = max(self.max_held, numbers)
        self.max_visualised = max(self.max_visualised, plies)
