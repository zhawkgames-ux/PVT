"""A company's latest reported figures: twelve months of results and the newest balance sheet.

Both valuation models start here, so the DCF and the comparison with peers always use the same
revenue, debt, cash and share count.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from app.finance.dcf import Bridge
from app.financials.facts import Fact
from app.financials.periods import History, Period, Report
from app.financials.picks import Missing, Note, Pick, Values, is_financial_firm
from app.financials.statements import Cell, Statements
from app.financials.valuation_items import (
    NoneReported,
    cash_total_with_investments,
    diluted_shares,
    investments,
    outside_owners,
    preferred_in_equity,
    preferred_stock,
)

Kind = Literal["reported", "history", "general", "missing"]


@dataclass(frozen=True, slots=True)
class StartingValue:
    value: float | None
    kind: Kind
    explanation: str
    notes: tuple[Note, ...] = ()
    facts: tuple[Fact, ...] = ()  # the filed amounts behind a reported value


@dataclass(frozen=True, slots=True)
class PastYear:
    """Twelve reported months, next to which the projection can be judged."""

    label: str
    end: Period
    revenue: float | None
    growth: float | None
    operating_income: float | None
    depreciation: float | None
    capex: float | None
    net_income: float | None = None

    @property
    def margin(self) -> float | None:
        return divide(self.operating_income, self.revenue)


@dataclass(frozen=True, slots=True)
class LatestFigures:
    year: PastYear  # the last four quarters, or the last fiscal year if that is newest
    is_recent: bool  # whether ``year`` is the last four quarters
    form: str  # of the report the balance sheet comes from, e.g. "10-Q"
    is_financial: bool  # a bank or an insurer
    annual_values: Values  # every figure of the last annual report
    book_equity: float | None  # what the balance sheet says the common shares are worth
    cash: StartingValue
    investments: StartingValue
    debt: StartingValue
    preferred_stock: StartingValue
    outside_owners: StartingValue
    diluted_shares: StartingValue

    def bridge(self) -> Bridge:
        return Bridge(
            cash=self.cash.value,
            investments=self.investments.value,
            debt=self.debt.value,
            preferred_stock=self.preferred_stock.value,
            outside_owners=self.outside_owners.value,
            diluted_shares=self.diluted_shares.value,
        )


def read_latest_figures(
    annual: Statements, quarterly: Statements, history: History
) -> LatestFigures:
    """Needs at least one annual period."""
    report = _latest_report(history)
    annual_report = history.annual_reports[-1] if history.annual_reports else report
    annual_values = annual_report.values(annual_report.period.start, annual_report.period.end)
    year = _last_twelve_months(annual, quarterly, report)
    if year is None:
        latest, balances, report, values = (
            past_years(annual)[-1],
            annual,
            annual_report,
            annual_values,
        )
    else:
        latest, balances = year, quarterly
        values = report.values(report.period.start, report.period.end)

    equity = balances.rows["shareholders_equity"][-1].value
    outstanding = balances.rows["shares_outstanding"][-1].value
    return LatestFigures(
        year=latest,
        is_recent=year is not None,
        form=report.filing.form,
        is_financial=is_financial_firm(annual_values),
        annual_values=annual_values,
        book_equity=None if equity is None else equity - preferred_in_equity(values),
        cash=_balance(balances.rows["cash"][-1], "Cash and equivalents"),
        investments=_investments(values),
        debt=_balance(balances.rows["debt"][-1], "Total debt"),
        preferred_stock=_claim(preferred_stock(values)),
        outside_owners=_claim(outside_owners(values)),
        diluted_shares=_shares(values, outstanding, report),
    )


# ------------------------------------------------------------------------- the basis


def _latest_report(history: History) -> Report:
    reports = (*history.annual_reports, *history.quarterly_reports)
    return max(reports, key=lambda report: (report.period.end, report.filing.filed))


def past_years(annual: Statements) -> list[PastYear]:
    revenues = [cell.value for cell in annual.rows["revenue"]]
    result = []
    for index, period in enumerate(annual.periods):
        before = index - 1
        follows = index > 0 and abs((period.start - annual.periods[before].end).days) < 32
        previous = revenues[before] if follows else None
        result.append(
            PastYear(
                label=period.label,
                end=period,
                revenue=revenues[index],
                growth=growth_rate(previous, revenues[index]),
                operating_income=annual.rows["operating_income"][index].value,
                depreciation=annual.rows["depreciation_and_amortization"][index].value,
                capex=annual.rows["capital_expenditures"][index].value,
                net_income=annual.rows["net_income"][index].value,
            )
        )
    return result


def _last_twelve_months(
    annual: Statements, quarterly: Statements, report: Report
) -> PastYear | None:
    """The last four quarters, if they reach further than the last fiscal year."""
    quarters = quarterly.periods[-4:]
    if len(quarters) < 4 or (quarters[-1].end - annual.periods[-1].end).days < 45:
        return None
    if abs((report.period.end - quarters[-1].end).days) > 10:
        return None
    if not 350 <= (quarters[-1].end - quarters[0].start).days <= 380:
        return None

    def total(metric_id: str, first: int = -4) -> float | None:
        last = first + 4
        cells = quarterly.rows[metric_id][first : last or None]
        values = [cell.value for cell in cells]
        if len(values) < 4 or any(value is None for value in values):
            return None
        return sum(value for value in values if value is not None)

    revenue = total("revenue")
    if revenue is None:
        return None
    year_before = quarterly.periods[-8:-4]
    follows = len(year_before) == 4 and (quarters[0].start - year_before[-1].end).days < 32
    return PastYear(
        label=f"last four quarters, to {quarters[-1].label}",
        end=quarters[-1],
        revenue=revenue,
        growth=growth_rate(total("revenue", -8) if follows else None, revenue),
        operating_income=total("operating_income"),
        depreciation=total("depreciation_and_amortization"),
        capex=total("capital_expenditures"),
        net_income=total("net_income"),
    )


# ------------------------------------------------------------------------ the bridge


def _balance(cell: Cell, label: str) -> StartingValue:
    if cell.value is None:
        text = f"{cell.missing_reason} Enter an amount, or 0 if there is none."
        return StartingValue(None, "missing", text)
    facts = tuple(part.fact for part in cell.parts)
    return StartingValue(cell.value, "reported", f"{label}.", cell.notes, facts)


def _investments(values: Values) -> StartingValue:
    hidden = cash_total_with_investments(values)
    if hidden is not None:
        total, cash = hidden
        text = "Cash with short-term investments, minus cash alone."
        return StartingValue(total.value - cash.value, "reported", text, facts=hidden)
    return _claim(investments(values))


def _claim(item: Pick | NoneReported) -> StartingValue:
    if isinstance(item, NoneReported):
        return StartingValue(0, "reported", f"{item.reason} Counted as zero.")
    text = f"{item.formula or 'As reported'}."
    return StartingValue(item.value, "reported", text, item.notes, item.facts)


def _shares(values: Values, outstanding: float | None, report: Report) -> StartingValue:
    result = diluted_shares(values, outstanding)
    notes: tuple[Note, ...] = ()
    if report.filing.form.startswith(("20-F", "40-F")):
        text = (
            "Foreign companies often trade in the US as depositary shares (ADS), which can stand "
            "for several ordinary shares or a part of one. The value here is per ordinary share."
        )
        notes = (Note("info", text),)
    if isinstance(result, Missing):
        if outstanding is None:
            text = f"{result.reason} Enter the number of shares."
            return StartingValue(None, "missing", text, notes)
        text = f"{result.reason} These are the shares outstanding, without options."
        return StartingValue(outstanding, "reported", text, notes)
    text = (
        f"Average over {report.period.label}, including the shares that options and convertible "
        "bonds would add."
    )
    return StartingValue(result.value, "reported", text, (*result.notes, *notes), result.facts)


# --------------------------------------------------------------------------- helpers


def growth_rate(before: float | None, after: float | None) -> float | None:
    return after / before - 1 if before and before > 0 and after is not None else None


def divide(amount: float | None, by: float | None) -> float | None:
    return amount / by if amount is not None and by is not None and by > 0 else None
