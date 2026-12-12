"""Figures calculated from the standard metrics: growth, margins, EBITDA, free cash flow, debt.

Every figure here has one formula, and every input can be traced to a filing. If an input is
missing, the result is missing too: pandas carries the gap through the calculation instead of
treating it as zero. A caution on an input is repeated on everything calculated from it.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import timedelta
from typing import Literal

import pandas as pd

from app.financials.periods import History, Period
from app.financials.picks import Note, is_bank
from app.financials.rules import METRICS
from app.financials.statements import Cell, Statements

_LABELS = {metric.id: metric.label.lower() for metric in METRICS}
_A_YEAR_EARLIER = (timedelta(days=350), timedelta(days=380))


@dataclass(frozen=True, slots=True)
class Ratio:
    id: str
    label: str
    unit: Literal["currency", "percent"]  # percentages are fractions: 0.25 means 25%
    formula: str
    inputs: tuple[str, ...]  # ids of the metrics it's calculated from
    calculate: Callable[[pd.DataFrame], pd.Series]
    for_banks: bool = True


@dataclass(frozen=True, slots=True)
class RatioCell:
    period: Period
    value: float | None
    notes: tuple[Note, ...] = ()
    missing_reason: str | None = None


def _share_of_revenue(table: pd.DataFrame, metric_id: str) -> pd.Series:
    """A margin only means something when there is revenue."""
    return table[metric_id] / table["revenue"].where(table["revenue"] > 0)


def _growth(table: pd.DataFrame) -> pd.Series:
    """Change since the same period of the year before, as a share of that earlier amount."""
    before = table["revenue_a_year_earlier"]
    return table["revenue"] / before.where(before > 0) - 1


RATIOS = (
    Ratio(
        "revenue_growth",
        "Revenue growth",
        "percent",
        "Revenue ÷ revenue a year earlier - 1",
        ("revenue",),
        _growth,
    ),
    Ratio(
        "operating_margin",
        "Operating margin",
        "percent",
        "Operating income ÷ revenue",
        ("operating_income", "revenue"),
        lambda table: _share_of_revenue(table, "operating_income"),
    ),
    Ratio(
        "net_margin",
        "Net margin",
        "percent",
        "Net income ÷ revenue",
        ("net_income", "revenue"),
        lambda table: _share_of_revenue(table, "net_income"),
    ),
    Ratio(
        "ebitda",
        "EBITDA",
        "currency",
        "Operating income + depreciation and amortization",
        ("operating_income", "depreciation_and_amortization"),
        lambda table: table["operating_income"] + table["depreciation_and_amortization"],
        for_banks=False,
    ),
    Ratio(
        "free_cash_flow",
        "Free cash flow",
        "currency",
        "Operating cash flow - capital expenditures",
        ("operating_cash_flow", "capital_expenditures"),
        lambda table: table["operating_cash_flow"] - table["capital_expenditures"],
        for_banks=False,
    ),
    Ratio(
        "net_debt",
        "Net debt",
        "currency",
        "Total debt - cash and equivalents",
        ("debt", "cash"),
        lambda table: table["debt"] - table["cash"],
        for_banks=False,
    ),
)


def calculate_ratios(
    statements: Statements, history: History
) -> Mapping[str, tuple[RatioCell, ...]]:
    """Every ratio for every period of the statements."""
    table = pd.DataFrame(
        {metric_id: [cell.value for cell in row] for metric_id, row in statements.rows.items()},
        dtype="float64",
    )
    earlier = [_a_year_earlier(statements.periods, period) for period in statements.periods]
    revenue = statements.rows["revenue"]
    table["revenue_a_year_earlier"] = pd.Series(
        [None if position is None else revenue[position].value for position in earlier],
        dtype="float64",
    )
    bank = _is_bank(history)

    results: dict[str, tuple[RatioCell, ...]] = {}
    for ratio in RATIOS:
        values = ratio.calculate(table)
        cells = []
        for position, period in enumerate(statements.periods):
            inputs = {name: statements.rows[name][position] for name in ratio.inputs}
            if ratio.id == "revenue_growth":
                previous = earlier[position]
                inputs["revenue a year earlier"] = None if previous is None else revenue[previous]
            if bank and not ratio.for_banks:
                reason = "Not meaningful for a bank: borrowing and lending are its business."
                cells.append(RatioCell(period, None, missing_reason=reason))
            else:
                cells.append(_ratio_cell(period, values.iloc[position], inputs))
        results[ratio.id] = tuple(cells)
    return results


def _ratio_cell(period: Period, value: float, inputs: Mapping[str, Cell | None]) -> RatioCell:
    absent = [name for name, cell in inputs.items() if cell is None or cell.value is None]
    if absent:
        names = " and ".join(_LABELS.get(name, name) for name in absent)
        return RatioCell(period, None, missing_reason=f"Can't be calculated without {names}.")
    if pd.isna(value):
        reason = "Can't be calculated, because the revenue it's divided by isn't positive."
        return RatioCell(period, None, missing_reason=reason)
    doubtful = [
        _LABELS.get(name, name)
        for name, cell in inputs.items()
        if cell is not None and any(note.level == "caution" for note in cell.notes)
    ]
    notes: tuple[Note, ...] = ()
    if doubtful:
        notes = (Note("caution", f"Based on {' and '.join(doubtful)}: see the caution there."),)
    return RatioCell(period, float(value), notes)


def _a_year_earlier(periods: tuple[Period, ...], period: Period) -> int | None:
    """Position of the same year or quarter one year before, if it's there."""
    shortest, longest = _A_YEAR_EARLIER
    for position, candidate in enumerate(periods):
        if shortest <= period.end - candidate.end <= longest:
            return position
    return None


def _is_bank(history: History) -> bool:
    if not history.annual_reports:
        return False
    latest = history.annual_reports[-1]
    return is_bank(latest.values(latest.period.start, latest.period.end))
