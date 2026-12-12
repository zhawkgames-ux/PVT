"""Scenarios and value ranges: how far the result moves when the assumptions do.

A scenario is the DCF with a few assumptions moved by a number of percentage points. The base
scenario is the DCF itself. Bear and bull are two other futures, and not the worst and the best
case that can happen.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, replace
from typing import Literal

from app.finance.dcf import Assumptions, Sensitivity

GENERAL_GROWTH_SHIFT = 0.02
GENERAL_MARGIN_SHARE = 0.10  # a tenth of the margin: two points mean little at 45%, a lot at 4%
SMALLEST_MARGIN_SHIFT = 0.005
GENERAL_WACC_SHIFT = 0.01

Position = Literal["below", "within", "above"]


@dataclass(frozen=True, slots=True)
class Shifts:
    """Changes in fractions: 0.02 means two percentage points more."""

    growth: float = 0.0  # in every projected year
    margin: float = 0.0  # in every projected year
    wacc: float = 0.0
    terminal_growth: float = 0.0


@dataclass(frozen=True, slots=True)
class ValueRange:
    """Values per share. ``middle`` is the result itself, or the median of the peers."""

    low: float
    middle: float
    high: float

    def position_of(self, price: float) -> Position:
        if price < self.low:
            return "below"
        return "above" if price > self.high else "within"


def shifted(assumptions: Assumptions, shifts: Shifts) -> Assumptions:
    a = assumptions
    return replace(
        a,
        revenue_growth=tuple(_add(rate, shifts.growth) for rate in a.revenue_growth),
        ebit_margin=tuple(_add(rate, shifts.margin) for rate in a.ebit_margin),
        wacc=_add(a.wacc, shifts.wacc),
        terminal_growth=_add(a.terminal_growth, shifts.terminal_growth),
    )


def general_shifts(assumptions: Assumptions) -> tuple[Shifts, Shifts]:
    """Bear and bull to start with. General values, not a view on this company."""
    average = sum(assumptions.ebit_margin) / len(assumptions.ebit_margin)
    margin = max(round(abs(average) * GENERAL_MARGIN_SHARE, 3), SMALLEST_MARGIN_SHIFT)
    bear = Shifts(-GENERAL_GROWTH_SHIFT, -margin, GENERAL_WACC_SHIFT)
    bull = Shifts(GENERAL_GROWTH_SHIFT, margin, -GENERAL_WACC_SHIFT)
    return bear, bull


def sensitivity_range(table: Sensitivity) -> ValueRange | None:
    """The lowest and highest value one step around the middle of the sensitivity table.

    The outer ring is left out: two points of WACC and one of growth at once is a lot. None when
    the table has no values per share, or when a step ends where the model has no answer.
    """
    row, column = len(table.waccs) // 2, len(table.terminal_growths) // 2
    middle = table.values[row][column]
    near = [line[column - 1 : column + 2] for line in table.values[row - 1 : row + 2]]
    values = [value for line in near for value in line]
    if not table.is_per_share or middle is None or any(value is None for value in values):
        return None
    return _range(middle, (value for value in values if value is not None))


def scenario_range(bear: float | None, base: float | None, bull: float | None) -> ValueRange | None:
    if bear is None or base is None or bull is None:
        return None
    return _range(base, (bear, base, bull))


def _range(middle: float, values: Iterable[float]) -> ValueRange:
    ordered = sorted(values)
    return ValueRange(ordered[0], middle, ordered[-1])


def _add(rate: float, shift: float) -> float:
    return round(rate + shift, 10)  # so that 0.1 + 0.2 is 0.3
