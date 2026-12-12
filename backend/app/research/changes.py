"""Find figures that moved more than usual. Fixed rules, no language model.

A change counts when it is large for the figure itself and also matters for the company. Without
the second condition a tiny debt that doubles would look important.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

from app.financials.ratios import RatioCell
from app.financials.statements import Cell, Statements


@dataclass(frozen=True, slots=True)
class Rule:
    metric_id: str
    label: str
    kind: Literal["points", "percent"]
    least: float  # 0.05: five points, or five percent
    least_of_revenue: float = 0.0  # for amounts: how much the change has to be of revenue


RULES = (
    Rule("revenue_growth", "Revenue growth", "points", 0.10),
    Rule("operating_margin", "Operating margin", "points", 0.04),
    Rule("net_margin", "Net margin", "points", 0.05),
    Rule("tax_rate", "Effective tax rate", "points", 0.08),
    Rule("free_cash_flow", "Free cash flow", "percent", 0.30, 0.03),
    Rule("capital_expenditures", "Capital expenditures", "percent", 0.35, 0.02),
    Rule("cash", "Cash and equivalents", "percent", 0.35, 0.05),
    Rule("debt", "Total debt", "percent", 0.25, 0.05),
    Rule("shares_outstanding", "Shares outstanding", "percent", 0.04),
)


@dataclass(frozen=True, slots=True)
class Change:
    metric_id: str
    label: str
    unit: Literal["percent", "currency", "shares"]
    period: str
    before_period: str
    before: float
    after: float
    difference: float | None  # points or percent as a fraction; None when the sign changed
    kind: Literal["points", "percent"]
    threshold: float
    is_doubtful: bool


def find_changes(
    statements: Statements, ratios: Mapping[str, Sequence[RatioCell]]
) -> tuple[Change, ...]:
    """Compare the latest period with the same one a year earlier."""
    periods = statements.periods
    if not periods:
        return ()
    latest = periods[-1]
    earlier = next(
        (
            index
            for index, period in enumerate(periods[:-1])
            if period.quarter == latest.quarter and period.fiscal_year == latest.fiscal_year - 1
        ),
        None,
    )
    if earlier is None:
        return ()
    revenue = statements.rows["revenue"][-1].value if "revenue" in statements.rows else None
    changes = []
    for rule in RULES:
        row: Sequence[Cell | RatioCell] = (
            statements.rows.get(rule.metric_id) or ratios.get(rule.metric_id) or ()
        )
        if row:
            change = _compare(rule, row[earlier], row[-1], revenue)
            if change:
                changes.append(change)
    return tuple(changes)


def _compare(
    rule: Rule, before: Cell | RatioCell, after: Cell | RatioCell, revenue: float | None
) -> Change | None:
    old, new = before.value, after.value
    if old is None or new is None:
        return None  # a missing figure is not a change
    difference: float | None
    if rule.kind == "points":
        difference = new - old
        is_large = round(abs(difference), 6) >= rule.least
    else:
        if rule.least_of_revenue and (
            revenue is None or abs(new - old) < rule.least_of_revenue * abs(revenue)
        ):
            return None
        # From a loss to a gain there is no meaningful percentage.
        difference = new / old - 1 if old > 0 and new >= 0 else None
        is_large = difference is None or abs(difference) >= rule.least
    if not is_large or old == new:
        return None
    unit: Literal["percent", "currency", "shares"] = "currency"
    if rule.kind == "points":
        unit = "percent"
    elif rule.metric_id == "shares_outstanding":
        unit = "shares"
    return Change(
        metric_id=rule.metric_id,
        label=rule.label,
        unit=unit,
        period=after.period.label,
        before_period=before.period.label,
        before=old,
        after=new,
        difference=difference,
        kind=rule.kind,
        threshold=rule.least,
        is_doubtful=any(note.level == "caution" for note in (*before.notes, *after.notes)),
    )
