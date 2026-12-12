"""Starting assumptions for a DCF, derived from what the company has reported.

They're a starting point for the user's own judgment and not a forecast. Each one says how it came
about, and belongs to one of four kinds:

* ``reported``: an amount from the latest balance sheet or report
* ``history``: calculated from the last fiscal years
* ``general``: a typical value that isn't specific to this company, because the reports can't
  tell (the discount rate) or have no usable figures
* ``missing``: the user has to enter it. Nothing is guessed, and nothing becomes zero silently.

Rates are rounded to 0.1%, so that the model calculates with exactly the numbers it shows.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from app.finance.dcf import Assumptions, Bridge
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
    preferred_stock,
    trade_working_capital,
)

HORIZONS = (5, 10)  # projected years the user can choose between
DEFAULT_HORIZON = 5
YEARS_OF_HISTORY = 3

GENERAL_WACC = 0.09
GENERAL_TERMINAL_GROWTH = 0.025
GENERAL_TAX_RATE = 0.21
# Steady state for 2.5% growth and assets that last about 15 years.
GENERAL_TERMINAL_DEPRECIATION_SHARE = 0.85
GENERAL_WORKING_CAPITAL_RATE = 0.10
GROWTH_LIMITS = (-0.10, 0.25)  # hardly any company keeps up more than this for years
UNEVEN_MARGIN = 0.08  # between the best and the worst of the averaged years
USUAL_TAX_RATES = (0.10, 0.40)
USUAL_WORKING_CAPITAL = (-0.20, 0.40)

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

    @property
    def margin(self) -> float | None:
        return _divide(self.operating_income, self.revenue)


@dataclass(frozen=True, slots=True)
class StartingPoint:
    basis: Period  # its last day is the date of the valuation
    base_label: str  # what the base revenue covers
    history: tuple[PastYear, ...]
    base_revenue: StartingValue
    revenue_growth: dict[int, tuple[float, ...]]  # per horizon
    growth_explanation: StartingValue
    ebit_margin: StartingValue
    tax_rate: StartingValue
    depreciation_rate: StartingValue
    capex_rate: StartingValue
    working_capital_rate: StartingValue
    wacc: StartingValue
    terminal_growth: StartingValue
    terminal_depreciation_share: StartingValue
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

    def assumptions(self) -> Assumptions | None:
        """The model's input, or None while a rate that only the user can know is missing."""
        rates = (
            self.base_revenue.value,
            self.ebit_margin.value,
            self.tax_rate.value,
            self.depreciation_rate.value,
            self.capex_rate.value,
            self.working_capital_rate.value,
            self.wacc.value,
            self.terminal_growth.value,
            self.terminal_depreciation_share.value,
        )
        if any(rate is None for rate in rates):
            return None
        revenue, margin, tax, depreciation, capex, working_capital, wacc, growth, share = rates
        return Assumptions(
            base_revenue=revenue,  # type: ignore[arg-type]
            revenue_growth=self.revenue_growth[DEFAULT_HORIZON],
            ebit_margin=(margin,) * DEFAULT_HORIZON,  # type: ignore[arg-type]
            tax_rate=tax,  # type: ignore[arg-type]
            depreciation_rate=depreciation,  # type: ignore[arg-type]
            capex_rate=capex,  # type: ignore[arg-type]
            working_capital_rate=working_capital,  # type: ignore[arg-type]
            wacc=wacc,  # type: ignore[arg-type]
            terminal_growth=growth,  # type: ignore[arg-type]
            terminal_depreciation_share=share,  # type: ignore[arg-type]
        )


class NoStartingPoint(Exception):
    """This model doesn't suit the company. The message says why."""


def derive_starting_point(
    annual: Statements, quarterly: Statements, history: History
) -> StartingPoint:
    if not annual.periods:
        raise NoStartingPoint("There is no annual report to start from.")
    report = _latest_report(history)
    values = report.values(report.period.start, report.period.end)
    annual_report = history.annual_reports[-1] if history.annual_reports else report
    annual_values = annual_report.values(annual_report.period.start, annual_report.period.end)
    if is_financial_firm(annual_values):
        raise NoStartingPoint(
            "This kind of DCF doesn't suit banks and insurers. Borrowing and lending is their "
            "business, so there is no meaningful cash flow before interest. Comparing them with "
            "similar companies works better, and that module comes next."
        )

    years = _past_years(annual)
    recent = _last_twelve_months(annual, quarterly, report)
    if recent is None:
        base, balances, column = years[-1], annual, -1
        report, values = annual_report, annual_values
    else:
        base, balances, column = recent, quarterly, -1
    if base.revenue is None or base.revenue <= 0:
        raise NoStartingPoint(
            "This company reports no revenue yet, or not under a standard tag. The model "
            "projects cash flows from revenue, so it has nothing to start from."
        )

    last_years = years[-YEARS_OF_HISTORY:]
    growth = _growth(years)
    outstanding = balances.rows["shares_outstanding"][column].value
    shown = years[-YEARS_OF_HISTORY:]
    return StartingPoint(
        basis=base.end,
        base_label=base.label,
        history=tuple(shown) if recent is None else (*shown, recent),
        base_revenue=StartingValue(base.revenue, "reported", f"Revenue, {base.label}."),
        revenue_growth={horizon: _fade(growth.value, horizon) for horizon in HORIZONS},
        growth_explanation=growth,
        ebit_margin=_margin(last_years, annual),
        tax_rate=_tax_rate(annual),
        depreciation_rate=_share_of_revenue(
            last_years,
            [y.depreciation for y in last_years],
            "Depreciation and amortization",
            annual.rows["depreciation_and_amortization"],
        ),
        capex_rate=_share_of_revenue(
            last_years,
            [y.capex for y in last_years],
            "Capital expenditures",
            annual.rows["capital_expenditures"],
        ),
        working_capital_rate=_working_capital(annual_values, years[-1]),
        wacc=StartingValue(
            GENERAL_WACC,
            "general",
            "A middle value for large companies, not calculated for this one. Riskier companies "
            "need a higher rate. It moves the result more than anything else, so choose it "
            "deliberately.",
        ),
        terminal_growth=StartingValue(
            GENERAL_TERMINAL_GROWTH,
            "general",
            "Roughly long-term inflation plus a little real growth. It shouldn't be higher than "
            "the growth of the whole economy.",
        ),
        terminal_depreciation_share=StartingValue(
            GENERAL_TERMINAL_DEPRECIATION_SHARE,
            "general",
            "After the projection the company grows slowly, so it invests a little more than its "
            "assets lose in value. 100% would mean no growth in assets at all.",
        ),
        cash=_balance(balances.rows["cash"][column], "Cash and equivalents"),
        investments=_investments(values),
        debt=_balance(balances.rows["debt"][column], "Total debt"),
        preferred_stock=_claim(preferred_stock(values)),
        outside_owners=_claim(outside_owners(values)),
        diluted_shares=_shares(values, outstanding, report),
    )


# ------------------------------------------------------------------------- the basis


def _latest_report(history: History) -> Report:
    reports = (*history.annual_reports, *history.quarterly_reports)
    return max(reports, key=lambda report: (report.period.end, report.filing.filed))


def _past_years(annual: Statements) -> list[PastYear]:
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
                growth=_growth_rate(previous, revenues[index]),
                operating_income=annual.rows["operating_income"][index].value,
                depreciation=annual.rows["depreciation_and_amortization"][index].value,
                capex=annual.rows["capital_expenditures"][index].value,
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
        growth=_growth_rate(total("revenue", -8) if follows else None, revenue),
        operating_income=total("operating_income"),
        depreciation=total("depreciation_and_amortization"),
        capex=total("capital_expenditures"),
    )


# ------------------------------------------------------------------------------ rates


def _growth(years: Sequence[PastYear]) -> StartingValue:
    """Average yearly growth, from the oldest of the last four fiscal years to the newest."""
    recent = list(years[-(YEARS_OF_HISTORY + 1) :])
    while len(recent) > 1 and (recent[0].revenue or 0) <= 0:
        recent.pop(0)
    first, last = recent[0], recent[-1]
    count = last.end.fiscal_year - first.end.fiscal_year
    fades = "It then moves in equal steps to terminal growth by the last projected year."
    if count < 1 or not first.revenue or not last.revenue or last.revenue <= 0:
        text = (
            f"There isn't enough history to calculate growth, so this is a general value. {fades}"
        )
        return StartingValue(GENERAL_TERMINAL_GROWTH, "general", text)
    rate = (last.revenue / first.revenue) ** (1 / count) - 1
    lowest, highest = GROWTH_LIMITS
    text = f"Starts with average yearly growth from {first.label} to {last.label} ({rate:.1%})"
    limited = min(max(rate, lowest), highest)
    if limited != rate:
        text += f", limited to {limited:.0%}, because such a pace rarely lasts"
    return StartingValue(_rounded(limited), "history", f"{text}. {fades}")


def _fade(first: float | None, horizon: int) -> tuple[float, ...]:
    assert first is not None
    step = (GENERAL_TERMINAL_GROWTH - first) / (horizon - 1)
    return tuple(_rounded(first + step * year) for year in range(horizon))


def _margin(years: Sequence[PastYear], annual: Statements) -> StartingValue:
    found = _average_share(years, [year.operating_income for year in years])
    if found is not None:
        rate, span = found
        text = f"Operating income as a share of revenue, average of {span}."
        notes = _recent_notes(annual.rows["operating_income"])
        margins = [year.margin for year in years if year.margin is not None]
        lowest, highest = min(margins), max(margins)
        if highest - lowest > UNEVEN_MARGIN:
            warning = (
                f"The margin ranged from {lowest:.1%} to {highest:.1%} in these years. One-off "
                "costs, such as a writedown, or a trend can make the average misleading."
            )
            notes = (Note("caution", warning), *notes)
        return StartingValue(_rounded(rate), "history", text, notes)
    text = "The company reports no operating income, so you need to enter a margin."
    pretax = _average_share(
        years, [cell.value for cell in annual.rows["pretax_income"][-len(years) :]]
    )
    if pretax is not None:
        rate, span = pretax
        text += (
            f" For orientation: income before tax was {rate:.1%} of revenue ({span}). That is "
            "after interest, so the operating margin is normally higher."
        )
    return StartingValue(None, "missing", text)


def _tax_rate(annual: Statements) -> StartingValue:
    pairs = [
        (tax.value, pretax.value)
        for tax, pretax in zip(
            annual.rows["income_tax"][-YEARS_OF_HISTORY:],
            annual.rows["pretax_income"][-YEARS_OF_HISTORY:],
            strict=True,
        )
        if tax.value is not None and pretax.value is not None
    ]
    labels = [period.label for period in annual.periods[-YEARS_OF_HISTORY:]]
    income = sum(pretax for _, pretax in pairs)
    lowest, highest = USUAL_TAX_RATES
    if len(pairs) == len(labels) and all(pretax > 0 for _, pretax in pairs):
        rate = sum(tax for tax, _ in pairs) / income
        if lowest <= rate <= highest:
            text = f"Income tax as a share of income before tax, average of {_span(labels)}."
            return StartingValue(_rounded(rate), "history", text)
        reason = f"The company's own rate of {rate:.1%} is unusual and unlikely to last"
    else:
        reason = "The last years had a loss or no complete tax figures"
    text = f"{reason}, so this is the US federal rate of {GENERAL_TAX_RATE:.0%}."
    return StartingValue(GENERAL_TAX_RATE, "general", text)


def _share_of_revenue(
    years: Sequence[PastYear], amounts: list[float | None], label: str, row: Sequence[Cell]
) -> StartingValue:
    found = _average_share(years, amounts)
    if found is None:
        text = f"{label} can't be found in the last reports, so you need to enter a rate."
        return StartingValue(None, "missing", text)
    rate, span = found
    text = f"{label} as a share of revenue, average of {span}."
    return StartingValue(max(_rounded(rate), 0.0), "history", text, _recent_notes(row))


def _working_capital(values: Values, year: PastYear) -> StartingValue:
    rate = _divide(trade_working_capital(values), year.revenue)
    lowest, highest = USUAL_WORKING_CAPITAL
    if rate is not None and lowest <= rate <= highest:
        text = (
            f"Receivables + inventory - accounts payable at the end of {year.label}, as a share of "
            "revenue. Each extra dollar of revenue is assumed to need the same share."
        )
        return StartingValue(_rounded(rate), "reported", text)
    reason = (
        "The last annual report doesn't tag receivables and payables in a standard way"
        if rate is None
        else f"The company's own share of {rate:.0%} is too unusual to continue"
    )
    text = (
        f"{reason}, so this is a typical value for large companies: each extra dollar of revenue "
        f"needs {GENERAL_WORKING_CAPITAL_RATE * 100:.0f} cents of working capital."
    )
    return StartingValue(GENERAL_WORKING_CAPITAL_RATE, "general", text)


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


def _recent_notes(row: Sequence[Cell]) -> tuple[Note, ...]:
    """The notes of the years an average is made of, each one once."""
    return tuple(dict.fromkeys(note for cell in row[-YEARS_OF_HISTORY:] for note in cell.notes))


def _average_share(
    years: Sequence[PastYear], amounts: Sequence[float | None]
) -> tuple[float, str] | None:
    """The amounts' share of revenue over all years that have both, and which years those are."""
    pairs = [
        (year.label, amount, year.revenue)
        for year, amount in zip(years, amounts, strict=True)
        if amount is not None and year.revenue is not None and year.revenue > 0
    ]
    if not pairs:
        return None
    rate = sum(amount for _, amount, _ in pairs) / sum(revenue for _, _, revenue in pairs)
    return rate, _span([label for label, _, _ in pairs])


def _span(labels: Sequence[str]) -> str:
    return labels[0] if len(labels) == 1 else f"{', '.join(labels[:-1])} and {labels[-1]}"


def _growth_rate(before: float | None, after: float | None) -> float | None:
    return after / before - 1 if before and before > 0 and after is not None else None


def _divide(amount: float | None, by: float | None) -> float | None:
    return amount / by if amount is not None and by is not None and by > 0 else None


def _rounded(rate: float) -> float:
    return round(rate, 3)
