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

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace

from app.finance.dcf import Assumptions, Bridge
from app.finance.latest import PastYear, StartingValue, divide, past_years, read_latest_figures
from app.financials.periods import History, Period
from app.financials.picks import Note, Values
from app.financials.statements import Cell, Statements
from app.financials.valuation_items import trade_working_capital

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

    def assumptions(self, horizon: int = DEFAULT_HORIZON) -> Assumptions | None:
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
            revenue_growth=self.revenue_growth[horizon],
            ebit_margin=(margin,) * horizon,  # type: ignore[arg-type]
            tax_rate=tax,  # type: ignore[arg-type]
            depreciation_rate=depreciation,  # type: ignore[arg-type]
            capex_rate=capex,  # type: ignore[arg-type]
            working_capital_rate=working_capital,  # type: ignore[arg-type]
            wacc=wacc,  # type: ignore[arg-type]
            terminal_growth=growth,  # type: ignore[arg-type]
            terminal_depreciation_share=share,  # type: ignore[arg-type]
        )


@dataclass(frozen=True, slots=True)
class Overrides:
    """The user's own assumptions. Everything else stays as derived from the reports."""

    horizon: int = DEFAULT_HORIZON
    mid_year: bool = True
    values: Mapping[str, float] = field(default_factory=dict)  # by name in StartingPoint
    revenue_growth: tuple[float, ...] | None = None  # one per projected year
    ebit_margin: tuple[float, ...] | None = None


def with_overrides(start: StartingPoint, overrides: Overrides) -> tuple[Assumptions | None, Bridge]:
    """The model's input, or None instead of the assumptions while a rate is missing."""
    values = dict(overrides.values)
    if overrides.ebit_margin is not None:
        values["ebit_margin"] = overrides.ebit_margin[0]
    changed = replace(
        start,
        **{name: replace(getattr(start, name), value=value) for name, value in values.items()},
    )
    assumptions = changed.assumptions(overrides.horizon)
    if assumptions is not None:
        assumptions = replace(
            assumptions,
            mid_year=overrides.mid_year,
            revenue_growth=overrides.revenue_growth or assumptions.revenue_growth,
            ebit_margin=overrides.ebit_margin or assumptions.ebit_margin,
        )
    return assumptions, changed.bridge()


class NoStartingPoint(Exception):
    """This model doesn't suit the company. The message says why."""


def derive_starting_point(
    annual: Statements, quarterly: Statements, history: History
) -> StartingPoint:
    if not annual.periods:
        raise NoStartingPoint("There is no annual report to start from.")
    latest = read_latest_figures(annual, quarterly, history)
    if latest.is_financial:
        raise NoStartingPoint(
            "This kind of DCF doesn't suit banks and insurers. Borrowing and lending is their "
            "business, so there is no meaningful cash flow before interest. Comparing them with "
            "similar companies on the Comps page works better."
        )

    years = past_years(annual)
    base = latest.year
    if base.revenue is None or base.revenue <= 0:
        raise NoStartingPoint(
            "This company reports no revenue yet, or not under a standard tag. The model "
            "projects cash flows from revenue, so it has nothing to start from."
        )

    last_years = years[-YEARS_OF_HISTORY:]
    growth = _growth(years)
    shown = years[-YEARS_OF_HISTORY:]
    return StartingPoint(
        basis=base.end,
        base_label=base.label,
        history=(*shown, base) if latest.is_recent else tuple(shown),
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
        working_capital_rate=_working_capital(latest.annual_values, years[-1]),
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
        cash=latest.cash,
        investments=latest.investments,
        debt=latest.debt,
        preferred_stock=latest.preferred_stock,
        outside_owners=latest.outside_owners,
        diluted_shares=latest.diluted_shares,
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
    rate = divide(trade_working_capital(values), year.revenue)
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


def _rounded(rate: float) -> float:
    return round(rate, 3)
