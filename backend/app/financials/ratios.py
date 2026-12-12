"""Figures calculated from the standard metrics: growth, margins, cash flow, returns, leverage.

Every figure here has one formula, and every input can be traced to a filing. If an input is
missing, the result is missing too: pandas carries the gap through the calculation instead of
treating it as zero. A caution on an input is repeated on everything calculated from it.

Comparing income with a balance sheet
* Income builds up over a year, while a balance sheet shows a single day. Returns therefore use
  the average of the balance at the end of the year and the one a year before.
* One quarter of income says little about a return, so quarterly columns use the sum of the last
  four quarters. A company's fourth quarter then shows the same return as its full year.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import timedelta
from enum import Enum
from itertools import pairwise
from typing import Literal

import pandas as pd

from app.financials.periods import History, Period
from app.financials.picks import Note, is_bank
from app.financials.rules import METRICS
from app.financials.statements import Cell, Statements

_LABELS = {metric.id: metric.label for metric in METRICS}
_A_YEAR = (timedelta(days=350), timedelta(days=380))
_NO_GAP = timedelta(days=15)


class Basis(Enum):
    """Which amount of a metric goes into a ratio."""

    PERIOD = "the period itself"
    A_YEAR_EARLIER = "the same period a year earlier"
    FULL_YEAR = "the fiscal year, or the last four quarters"
    AVERAGE = "average of the balance now and a year earlier"


Input = tuple[str, Basis]  # metric id and basis
Table = pd.DataFrame  # one column per Input, one row per period

REVENUE: Input = ("revenue", Basis.PERIOD)
REVENUE_BEFORE: Input = ("revenue", Basis.A_YEAR_EARLIER)
OPERATING_INCOME: Input = ("operating_income", Basis.PERIOD)
PRETAX_INCOME: Input = ("pretax_income", Basis.PERIOD)
INCOME_TAX: Input = ("income_tax", Basis.PERIOD)
NET_INCOME: Input = ("net_income", Basis.PERIOD)
DEPRECIATION: Input = ("depreciation_and_amortization", Basis.PERIOD)
OPERATING_CASH_FLOW: Input = ("operating_cash_flow", Basis.PERIOD)
CAPITAL_EXPENDITURES: Input = ("capital_expenditures", Basis.PERIOD)
CASH: Input = ("cash", Basis.PERIOD)
DEBT: Input = ("debt", Basis.PERIOD)
EQUITY: Input = ("shareholders_equity", Basis.PERIOD)

YEAR_OPERATING_INCOME: Input = ("operating_income", Basis.FULL_YEAR)
YEAR_PRETAX_INCOME: Input = ("pretax_income", Basis.FULL_YEAR)
YEAR_INCOME_TAX: Input = ("income_tax", Basis.FULL_YEAR)
YEAR_NET_INCOME: Input = ("net_income", Basis.FULL_YEAR)
YEAR_DEPRECIATION: Input = ("depreciation_and_amortization", Basis.FULL_YEAR)

AVERAGE_CASH: Input = ("cash", Basis.AVERAGE)
AVERAGE_DEBT: Input = ("debt", Basis.AVERAGE)
AVERAGE_EQUITY: Input = ("shareholders_equity", Basis.AVERAGE)
AVERAGE_TOTAL_EQUITY: Input = ("total_equity", Basis.AVERAGE)


@dataclass(frozen=True, slots=True)
class Condition:
    """What must hold for a ratio to mean anything, and what to say when it doesn't."""

    holds: Callable[[Table], pd.Series]
    otherwise: str


@dataclass(frozen=True, slots=True)
class Ratio:
    id: str
    label: str
    unit: Literal["currency", "percent", "multiple"]  # percentages are fractions: 0.25 means 25%
    meaning: str
    formula: str
    inputs: tuple[Input, ...]
    calculate: Callable[[Table], pd.Series]
    conditions: tuple[Condition, ...] = ()
    for_banks: bool = True
    extreme_beyond: float | None = None  # in either direction


@dataclass(frozen=True, slots=True)
class RatioInput:
    """An amount that went into a ratio, such as "Average total debt"."""

    metric_id: str
    label: str
    value: float | None


@dataclass(frozen=True, slots=True)
class RatioCell:
    period: Period
    value: float | None
    inputs: tuple[RatioInput, ...] = ()
    notes: tuple[Note, ...] = ()
    missing_reason: str | None = None


def _tax_rate(table: Table) -> pd.Series:
    return table[YEAR_INCOME_TAX] / table[YEAR_PRETAX_INCOME]


def _invested_capital(table: Table) -> pd.Series:
    return table[AVERAGE_DEBT] + table[AVERAGE_TOTAL_EQUITY] - table[AVERAGE_CASH]


def _ebitda_of_the_year(table: Table) -> pd.Series:
    return table[YEAR_OPERATING_INCOME] + table[YEAR_DEPRECIATION]


_HAS_REVENUE = Condition(
    lambda table: table[REVENUE] > 0,
    "Can't be calculated, because the revenue it's divided by isn't positive.",
)
_NEGATIVE_EQUITY = (
    "Not meaningful, because shareholders' equity isn't positive. Past losses can cause that, "
    "and so can buying back many shares."
)

RATIOS = (
    Ratio(
        "revenue_growth",
        "Revenue growth",
        "percent",
        "How much revenue changed compared with the same period a year earlier.",
        "Revenue ÷ revenue a year earlier - 1",
        (REVENUE, REVENUE_BEFORE),
        lambda table: table[REVENUE] / table[REVENUE_BEFORE] - 1,
        (
            Condition(
                lambda table: table[REVENUE_BEFORE] > 0,
                "Can't be calculated, because the revenue it's divided by isn't positive.",
            ),
        ),
    ),
    Ratio(
        "operating_margin",
        "Operating margin",
        "percent",
        "How much of each dollar of revenue is left after the costs of running the business.",
        "Operating income ÷ revenue",
        (OPERATING_INCOME, REVENUE),
        lambda table: table[OPERATING_INCOME] / table[REVENUE],
        (_HAS_REVENUE,),
    ),
    Ratio(
        "net_margin",
        "Net margin",
        "percent",
        "How much of each dollar of revenue is left for the shareholders after all costs.",
        "Net income ÷ revenue",
        (NET_INCOME, REVENUE),
        lambda table: table[NET_INCOME] / table[REVENUE],
        (_HAS_REVENUE,),
    ),
    Ratio(
        "tax_rate",
        "Effective tax rate",
        "percent",
        "The share of pre-tax income that goes to income tax.",
        "Income tax ÷ income before tax",
        (INCOME_TAX, PRETAX_INCOME),
        lambda table: table[INCOME_TAX] / table[PRETAX_INCOME],
        (
            Condition(
                lambda table: table[PRETAX_INCOME] > 0,
                "Not meaningful, because there was no profit before tax.",
            ),
        ),
    ),
    Ratio(
        "ebitda",
        "EBITDA",
        "currency",
        "Earnings before interest, tax, depreciation and amortization.",
        "Operating income + depreciation and amortization",
        (OPERATING_INCOME, DEPRECIATION),
        lambda table: table[OPERATING_INCOME] + table[DEPRECIATION],
        for_banks=False,
    ),
    Ratio(
        "free_cash_flow",
        "Free cash flow",
        "currency",
        "Cash left after the spending needed to keep up and expand the business.",
        "Operating cash flow - capital expenditures",
        (OPERATING_CASH_FLOW, CAPITAL_EXPENDITURES),
        lambda table: table[OPERATING_CASH_FLOW] - table[CAPITAL_EXPENDITURES],
        for_banks=False,
    ),
    Ratio(
        "net_debt",
        "Net debt",
        "currency",
        "Debt that would be left if all cash were used to repay it. Negative when there is more "
        "cash than debt.",
        "Total debt - cash and equivalents",
        (DEBT, CASH),
        lambda table: table[DEBT] - table[CASH],
        for_banks=False,
    ),
    Ratio(
        "return_on_equity",
        "Return on equity",
        "percent",
        "Profit per dollar of the shareholders' capital. Debt and share buybacks raise it too, so "
        "read it together with the leverage below.",
        "Net income of the year ÷ average shareholders' equity",
        (YEAR_NET_INCOME, AVERAGE_EQUITY),
        lambda table: table[YEAR_NET_INCOME] / table[AVERAGE_EQUITY],
        (Condition(lambda table: table[AVERAGE_EQUITY] > 0, _NEGATIVE_EQUITY),),
        extreme_beyond=1,
    ),
    Ratio(
        "return_on_invested_capital",
        "Return on invested capital",
        "percent",
        "Profit from the business after tax, per dollar of capital from lenders and owners. It "
        "doesn't depend on how the company is financed.",
        "Operating income of the year × (1 - income tax ÷ income before tax) ÷ average of (total "
        "debt + total equity - cash)",
        (
            YEAR_OPERATING_INCOME,
            YEAR_INCOME_TAX,
            YEAR_PRETAX_INCOME,
            AVERAGE_DEBT,
            AVERAGE_TOTAL_EQUITY,
            AVERAGE_CASH,
        ),
        lambda table: (
            table[YEAR_OPERATING_INCOME] * (1 - _tax_rate(table)) / _invested_capital(table)
        ),
        (
            Condition(
                lambda table: table[YEAR_PRETAX_INCOME] > 0,
                "Can't be calculated, because without a profit before tax there is no tax rate.",
            ),
            Condition(
                lambda table: _tax_rate(table).between(0, 0.5),
                "Not meaningful, because one-time effects pushed the year's tax rate below 0% or "
                "above 50%.",
            ),
            Condition(
                lambda table: _invested_capital(table) > 0,
                "Not meaningful, because the company has more cash than capital from lenders and "
                "owners together.",
            ),
        ),
        for_banks=False,
        extreme_beyond=1,
    ),
    Ratio(
        "debt_to_equity",
        "Debt to equity",
        "multiple",
        "Dollars borrowed per dollar of shareholders' equity.",
        "Total debt ÷ shareholders' equity",
        (DEBT, EQUITY),
        lambda table: table[DEBT] / table[EQUITY],
        (Condition(lambda table: table[EQUITY] > 0, _NEGATIVE_EQUITY),),
        for_banks=False,
        extreme_beyond=10,
    ),
    Ratio(
        "net_debt_to_ebitda",
        "Net debt to EBITDA",
        "multiple",
        "Roughly how many years of EBITDA it would take to repay the net debt. Negative when "
        "there is more cash than debt.",
        "(Total debt - cash) ÷ (operating income + depreciation and amortization of the year)",
        (DEBT, CASH, YEAR_OPERATING_INCOME, YEAR_DEPRECIATION),
        lambda table: (table[DEBT] - table[CASH]) / _ebitda_of_the_year(table),
        (
            Condition(
                lambda table: _ebitda_of_the_year(table) > 0,
                "Not meaningful, because EBITDA isn't positive.",
            ),
        ),
        for_banks=False,
        extreme_beyond=15,
    ),
)


@dataclass(frozen=True, slots=True)
class _Amount:
    """One input for one period. ``absent`` and ``doubtful`` name the cells with a problem."""

    label: str
    value: float | None
    absent: tuple[str, ...] = ()
    doubtful: tuple[str, ...] = ()


def calculate_ratios(
    statements: Statements, history: History
) -> Mapping[str, tuple[RatioCell, ...]]:
    """Every ratio for every period of the statements."""
    amounts = _gather_inputs(statements)
    table = _as_table(amounts)
    bank = _is_bank(history)
    results: dict[str, tuple[RatioCell, ...]] = {}
    for ratio in RATIOS:
        if bank and not ratio.for_banks:
            reason = "Not meaningful for a bank: borrowing and lending are its business."
            results[ratio.id] = tuple(
                RatioCell(period, None, missing_reason=reason) for period in statements.periods
            )
            continue
        values = ratio.calculate(table)
        conditions = [
            (condition.holds(table), condition.otherwise) for condition in ratio.conditions
        ]
        results[ratio.id] = tuple(
            _ratio_cell(
                ratio,
                period,
                values.iloc[position],
                {key: amounts[key][position] for key in ratio.inputs},
                next((text for holds, text in conditions if not holds.iloc[position]), None),
            )
            for position, period in enumerate(statements.periods)
        )
    return results


def _ratio_cell(
    ratio: Ratio,
    period: Period,
    value: float,
    inputs: Mapping[Input, _Amount],
    objection: str | None,
) -> RatioCell:
    shown = tuple(
        RatioInput(metric_id, amount.label, amount.value)
        for (metric_id, _), amount in inputs.items()
    )
    absent = _unique(name for amount in inputs.values() for name in amount.absent)
    if absent:
        reason = f"Can't be calculated without {_listed(absent)}."
        return RatioCell(period, None, shown, missing_reason=reason)
    if objection is not None:
        return RatioCell(period, None, shown, missing_reason=objection)
    doubtful = _unique(name for amount in inputs.values() for name in amount.doubtful)
    notes: list[Note] = []
    if doubtful:
        notes.append(Note("caution", f"Based on {_listed(doubtful)}: see the caution there."))
    if ratio.extreme_beyond is not None and abs(value) > ratio.extreme_beyond:
        text = (
            "Extreme, because the amount it's divided by is small. Even a small change there moves "
            "this figure a lot."
        )
        notes.append(Note("info", text))
    return RatioCell(period, float(value), shown, tuple(notes))


# ------------------------------------------------------------------------------ inputs


def _gather_inputs(statements: Statements) -> dict[Input, list[_Amount]]:
    """The amounts behind all ratios, one per period."""
    periods = statements.periods
    earlier = [_a_year_earlier(periods, period) for period in periods]
    last_year = [_full_year(periods, position) for position in range(len(periods))]
    find: dict[Basis, Callable[[str, tuple[Cell, ...], int], _Amount]] = {
        Basis.PERIOD: lambda label, row, at: _single(label, row[at]),
        Basis.A_YEAR_EARLIER: lambda label, row, at: _single(
            f"{label} a year earlier", _cell_at(row, earlier[at])
        ),
        Basis.FULL_YEAR: lambda label, row, at: _sum(label, row, at, last_year[at]),
        Basis.AVERAGE: lambda label, row, at: _average(label, row[at], _cell_at(row, earlier[at])),
    }
    return {
        (metric_id, basis): [
            find[basis](_LABELS[metric_id], statements.rows[metric_id], position)
            for position in range(len(periods))
        ]
        for ratio in RATIOS
        for metric_id, basis in ratio.inputs
    }


def _as_table(amounts: Mapping[Input, list[_Amount]]) -> Table:
    columns = {
        key: pd.Series([amount.value for amount in row], dtype="float64")
        for key, row in amounts.items()
    }
    table = pd.concat(list(columns.values()), axis=1)
    table.columns = pd.Index(list(columns), tupleize_cols=False)
    return table


def _single(label: str, cell: Cell | None) -> _Amount:
    name = _in_sentence(label)
    if cell is None or cell.value is None:
        return _Amount(label, None, absent=(name,))
    return _Amount(label, cell.value, doubtful=(name,) if _is_doubtful(cell) else ())


def _sum(label: str, row: tuple[Cell, ...], at: int, positions: tuple[int, ...]) -> _Amount:
    if positions == (at,):  # a fiscal year is already complete
        return _single(label, row[at])
    values = [row[position].value for position in positions]
    known = [value for value in values if value is not None]
    long_label, name = f"{label}, last four quarters", _in_sentence(label)
    if not positions or len(known) < len(values):
        absent = f"{name} for each of the last four quarters"
        return _Amount(long_label, None, absent=(absent,))
    doubtful = any(_is_doubtful(row[position]) for position in positions)
    return _Amount(
        long_label, sum(known), doubtful=(f"{name} of the last four quarters",) if doubtful else ()
    )


def _average(label: str, now: Cell, before: Cell | None) -> _Amount:
    ends = (_single(label, now), _single(f"{label} a year earlier", before))
    values = [end.value for end in ends if end.value is not None]
    return _Amount(
        label=f"Average {_in_sentence(label)}",
        value=sum(values) / 2 if len(values) == 2 else None,
        absent=next((end.absent for end in ends if end.absent), ()),
        doubtful=tuple(name for end in ends for name in end.doubtful),
    )


def _cell_at(row: tuple[Cell, ...], position: int | None) -> Cell | None:
    return None if position is None else row[position]


def _is_doubtful(cell: Cell) -> bool:
    return any(note.level == "caution" for note in cell.notes)


def _in_sentence(label: str) -> str:
    return label[0].lower() + label[1:]


def _listed(names: list[str]) -> str:
    """ "a", "a and b", or "a, b and c"."""
    return " and ".join(filter(None, (", ".join(names[:-1]), names[-1])))


def _unique(names: Iterable[str]) -> list[str]:
    return list(dict.fromkeys(names))


def _a_year_earlier(periods: tuple[Period, ...], period: Period) -> int | None:
    """Position of the same year or quarter one year before, if it's there."""
    shortest, longest = _A_YEAR
    for position, candidate in enumerate(periods):
        if shortest <= period.end - candidate.end <= longest:
            return position
    return None


def _full_year(periods: tuple[Period, ...], position: int) -> tuple[int, ...]:
    """Positions that make up the year ending with this period. Empty if a quarter is absent."""
    if periods[position].quarter is None:
        return (position,)
    positions = tuple(range(position - 3, position + 1))
    if positions[0] < 0:
        return ()
    if any(abs(periods[b].start - periods[a].end) > _NO_GAP for a, b in pairwise(positions)):
        return ()
    return positions


def _is_bank(history: History) -> bool:
    if not history.annual_reports:
        return False
    latest = history.annual_reports[-1]
    return is_bank(latest.values(latest.period.start, latest.period.end))
