"""Time strategies: how a human divides the game's hours between critical moves.

The only hard limit is the total for the game. On each critical move a strategy
names an allowance in seconds, given the time left and how hard the choice looks
(0 to 1), and the player uses the largest pattern that fits it; an allowance too
small for any pattern means playing the intuitive move.
"""

from __future__ import annotations

import tomllib
from functools import cache

from .config import ROOT


@cache
def calc_cfg() -> dict:
    return tomllib.loads((ROOT / "config/calc.toml").read_text())


def difficulty(top_probability: float) -> float:
    """The human's sense of how open the choice is: 0 when one move is obvious."""
    return min(1.0, max(0.0, 1.0 - top_probability))


class TimeStrategy:
    name = "base"

    def __init__(self, total: float, expected_critical: float | None = None):
        self.cfg = calc_cfg()["time"]
        self.total = total
        self.expected = expected_critical or self.cfg["expected_critical"]
        self.done = 0

    def _expected_left(self) -> float:
        return max(self.cfg["min_expected_left"], self.expected - self.done)

    def allowance(self, left: float, hard: float) -> float:
        """Seconds for this critical move; never more than is left."""
        a = min(left, self._allow(left, hard))
        self.done += 1
        return a

    def _allow(self, left: float, hard: float) -> float:
        raise NotImplementedError


class Even(TimeStrategy):
    """The same time on every critical move."""
    name = "even"

    def _allow(self, left, hard):
        return self.total / self.expected


class Adaptive(TimeStrategy):
    """More on harder choices, from the time left and the critical moves to come."""
    name = "adaptive"

    def _allow(self, left, hard):
        c = self.cfg["adaptive"]
        return left / self._expected_left() * (c["min_share"] + (c["max_share"] - c["min_share"]) * hard)


class FewDeep(TimeStrategy):
    """Long thinks on the hardest choices, intuition elsewhere."""
    name = "few-deep"

    def _allow(self, left, hard):
        c = self.cfg["few_deep"]
        return c["minutes"] * 60 if hard >= c["min_difficulty"] else 0.0


STRATEGIES = {s.name: s for s in (Even, Adaptive, FewDeep)}


def make_strategy(name: str, budget_hours: float, expected_critical: float | None = None) -> TimeStrategy:
    try:
        return STRATEGIES[name](budget_hours * 3600, expected_critical)
    except KeyError:
        raise ValueError(f"unknown time strategy {name!r}; choose from {sorted(STRATEGIES)}") from None


def choose_pattern(allowance: float, seconds: dict[str, float]) -> str | None:
    """The most expensive pattern whose planned cost fits the allowance."""
    fits = [(s, n) for n, s in seconds.items() if s <= allowance]
    return max(fits)[1] if fits else None
