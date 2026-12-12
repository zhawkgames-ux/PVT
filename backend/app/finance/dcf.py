"""Unlevered discounted cash flow model.

A company is worth the cash it will produce for everyone who financed it, discounted to today.

1. Project each year's unlevered free cash flow:
   UFCF = EBIT x (1 - tax rate) + D&A - capital expenditures - increase in working capital
2. Discount it at the WACC, the yearly return that lenders and owners together require.
3. Value everything after the last projected year with the Gordon growth formula:
   terminal value = UFCF of the year after / (WACC - terminal growth)
   Today's gap between investment and D&A can't last, so in that year the larger one moves to the
   smaller. An expansion ends, and capital expenditures come down. Or the amortization of past
   acquisitions runs out: then D&A falls, and operating profit rises by the same amount.
4. The sum is the enterprise value. To get to the value for shareholders, add what the company
   owns besides its business and subtract what belongs to others:
   equity value = enterprise value + cash + investments - debt - preferred - outside owners

Rates are fractions (0.09 means 9%) and amounts are in full units of one currency. Nothing here
reads data or fills gaps: a bridge item that isn't known is None, and then there is no equity value.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from typing import Literal, NamedTuple

MAX_YEARS = 10
WACC_STEPS = (-0.02, -0.01, 0.0, 0.01, 0.02)
GROWTH_STEPS = (-0.01, -0.005, 0.0, 0.005, 0.01)

# Beyond these the model still calculates, but says why the result deserves a second look.
HIGH_TERMINAL_SHARE = 0.80
HIGH_TERMINAL_GROWTH = 0.04
SMALL_SPREAD = 0.03
NOTABLE_CHANGE = 0.01  # of revenue, between the projection and the time after it


class DcfInputError(ValueError):
    """The assumptions can't be calculated with. The message is meant for the user."""


@dataclass(frozen=True, slots=True)
class Assumptions:
    base_revenue: float  # of the twelve months before the projection starts
    revenue_growth: tuple[float, ...]  # one per projected year
    ebit_margin: tuple[float, ...]  # one per projected year
    tax_rate: float
    depreciation_rate: float  # D&A as a share of revenue
    capex_rate: float  # capital expenditures as a share of revenue
    working_capital_rate: float  # extra working capital per extra unit of revenue
    wacc: float
    terminal_growth: float
    terminal_depreciation_share: float  # D&A over capital expenditures, after the projection
    mid_year: bool = True  # cash arrives over the year, on average in the middle


@dataclass(frozen=True, slots=True)
class Bridge:
    """What lies between enterprise value and the value per share. None means unknown."""

    cash: float | None
    investments: float | None
    debt: float | None
    preferred_stock: float | None
    outside_owners: float | None  # non-controlling interests in subsidiaries
    diluted_shares: float | None


@dataclass(frozen=True, slots=True)
class CashFlow:
    """One year of the projection."""

    growth: float
    margin: float
    revenue: float
    ebit: float
    tax: float
    depreciation: float
    capex: float
    working_capital_increase: float

    @property
    def free_cash_flow(self) -> float:
        after_tax = self.ebit - self.tax
        return after_tax + self.depreciation - self.capex - self.working_capital_increase


@dataclass(frozen=True, slots=True)
class ProjectedYear:
    cash_flow: CashFlow
    discount_factor: float

    @property
    def present_value(self) -> float:
        return self.cash_flow.free_cash_flow * self.discount_factor


class Sensitivity(NamedTuple):
    waccs: tuple[float, ...]
    terminal_growths: tuple[float, ...]
    values: tuple[tuple[float | None, ...], ...]  # [wacc][growth]; None where growth >= WACC
    is_per_share: bool  # otherwise the values are enterprise values


class Remark(NamedTuple):
    level: Literal["info", "caution"]
    text: str


@dataclass(frozen=True, slots=True)
class Valuation:
    years: tuple[ProjectedYear, ...]
    terminal_year: CashFlow  # the first year after the projection
    terminal_value: float  # at the end of the projection
    terminal_discount_factor: float
    enterprise_value: float
    equity_value: float | None
    value_per_share: float | None

    @property
    def present_value_of_terminal(self) -> float:
        return self.terminal_value * self.terminal_discount_factor

    @property
    def terminal_share(self) -> float | None:
        """Part of the enterprise value that comes after the projection."""
        if self.enterprise_value <= 0:
            return None
        return self.present_value_of_terminal / self.enterprise_value

    @property
    def terminal_ebitda_multiple(self) -> float | None:
        """Terminal value over the last projected year's EBITDA, to compare with other companies."""
        last = self.years[-1].cash_flow
        ebitda = last.ebit + last.depreciation
        return self.terminal_value / ebitda if ebitda > 0 else None


def value_company(assumptions: Assumptions, bridge: Bridge) -> Valuation:
    _check(assumptions, bridge)
    a = assumptions
    years: list[ProjectedYear] = []
    revenue = a.base_revenue
    for number, (growth, margin) in enumerate(
        zip(a.revenue_growth, a.ebit_margin, strict=True), start=1
    ):
        cash_flow = _cash_flow(a, revenue, growth, margin, a.depreciation_rate, a.capex_rate)
        years.append(ProjectedYear(cash_flow, _discount_factor(a, number)))
        revenue = cash_flow.revenue

    # A full projection of the next year, rather than last year's cash flow plus growth: working
    # capital must grow at the terminal rate, not at the rate of the last projected year.
    terminal_year = _terminal_year(a, revenue)
    terminal_value = terminal_year.free_cash_flow / (a.wacc - a.terminal_growth)
    # Gordon's formula puts the value one year before its first cash flow. With mid-year flows
    # that first one arrives half a year earlier, and so the value moves by half a year too.
    terminal_factor = years[-1].discount_factor

    enterprise_value = sum(y.present_value for y in years) + terminal_value * terminal_factor
    equity_value = equity_value_of(enterprise_value, bridge)
    per_share = (
        equity_value / bridge.diluted_shares
        if equity_value is not None and bridge.diluted_shares is not None
        else None
    )
    valuation = Valuation(
        years=tuple(years),
        terminal_year=terminal_year,
        terminal_value=terminal_value,
        terminal_discount_factor=terminal_factor,
        enterprise_value=enterprise_value,
        equity_value=equity_value,
        value_per_share=per_share,
    )
    if not math.isfinite(enterprise_value):
        raise DcfInputError("These assumptions lead to numbers too large to calculate with.")
    return valuation


def sensitivity(assumptions: Assumptions, bridge: Bridge) -> Sensitivity:
    """The result for higher and lower discount rates and terminal growth rates."""
    waccs = tuple(round(assumptions.wacc + step, 6) for step in WACC_STEPS)
    growths = tuple(round(assumptions.terminal_growth + step, 6) for step in GROWTH_STEPS)
    center = value_company(assumptions, bridge)
    is_per_share = center.value_per_share is not None

    def result(wacc: float, growth: float) -> float | None:
        changed = replace(assumptions, wacc=wacc, terminal_growth=growth)
        try:
            valuation = value_company(changed, bridge)
        except DcfInputError:
            return None
        return valuation.value_per_share if is_per_share else valuation.enterprise_value

    values = tuple(tuple(result(wacc, growth) for growth in growths) for wacc in waccs)
    return Sensitivity(waccs, growths, values, is_per_share)


def review(assumptions: Assumptions, valuation: Valuation) -> tuple[Remark, ...]:
    """What a careful reader would question about the result."""
    a, terminal = assumptions, valuation.terminal_year
    notes: list[Remark] = []
    if terminal.free_cash_flow <= 0:
        text = (
            "The business still uses more cash than it earns after the last projected year. The "
            "model then assumes that this goes on forever, so the result isn't meaningful."
        )
        return (Remark("caution", text),)
    if valuation.equity_value is not None and valuation.equity_value < 0:
        text = "With these assumptions the company's debt is higher than the value of its business."
        notes.append(Remark("caution", text))
    if a.terminal_growth > HIGH_TERMINAL_GROWTH:
        text = (
            f"Terminal growth above {HIGH_TERMINAL_GROWTH:.0%} means that the company eventually "
            "outgrows the whole economy."
        )
        notes.append(Remark("caution", text))
    if a.wacc - a.terminal_growth < SMALL_SPREAD:
        text = (
            "The discount rate is close to terminal growth. Small changes to either one then "
            "move the result a lot."
        )
        notes.append(Remark("caution", text))
    share = valuation.terminal_share
    if share is not None and share > HIGH_TERMINAL_SHARE:
        text = (
            f"{share:.0%} of the enterprise value comes from the years after the projection, "
            "which are the hardest to predict."
        )
        notes.append(Remark("info", text))
    margin = a.ebit_margin[-1]
    capex_rate = terminal.capex / terminal.revenue
    if terminal.margin > margin + NOTABLE_CHANGE:
        text = (
            f"After the projection the operating margin rises from {margin:.1%} to "
            f"{terminal.margin:.1%}. Depreciation and amortization are much higher than "
            "investment today, normally because of past acquisitions, and that runs out."
        )
        notes.append(Remark("info", text))
    elif capex_rate < a.capex_rate - NOTABLE_CHANGE:
        text = (
            f"After the projection capital expenditures fall from {a.capex_rate:.1%} to "
            f"{capex_rate:.1%} of revenue, because today's expansion can't go on forever. If the "
            "new assets lower later profits through depreciation, use a lower margin."
        )
        notes.append(Remark("info", text))
    if a.terminal_growth > 0 and a.terminal_depreciation_share > 1:
        text = (
            "After the projection, depreciation stays above capital expenditures forever. A "
            "growing business has to invest more than its assets lose in value."
        )
        notes.append(Remark("caution", text))
    return tuple(notes)


# ------------------------------------------------------------------------------ steps


def _cash_flow(
    a: Assumptions,
    previous_revenue: float,
    growth: float,
    margin: float,
    depreciation_rate: float,
    capex_rate: float,
) -> CashFlow:
    revenue = previous_revenue * (1 + growth)
    ebit = revenue * margin
    return CashFlow(
        growth=growth,
        margin=margin,
        revenue=revenue,
        ebit=ebit,
        tax=max(ebit, 0.0) * a.tax_rate,  # a loss costs no tax, but brings no refund either
        depreciation=revenue * depreciation_rate,
        capex=revenue * capex_rate,
        working_capital_increase=(revenue - previous_revenue) * a.working_capital_rate,
    )


def _terminal_year(a: Assumptions, previous_revenue: float) -> CashFlow:
    """The first year of slow, steady growth. Profit before D&A stays at the same share."""
    share = a.terminal_depreciation_share
    capex_rate = min(a.capex_rate, a.depreciation_rate / share) if share > 0 else a.capex_rate
    depreciation_rate = capex_rate * share
    margin = a.ebit_margin[-1] + a.depreciation_rate - depreciation_rate
    return _cash_flow(a, previous_revenue, a.terminal_growth, margin, depreciation_rate, capex_rate)


def _discount_factor(a: Assumptions, year: int) -> float:
    return (1 + a.wacc) ** -(year - 0.5 if a.mid_year else year)


def equity_value_of(enterprise_value: float, bridge: Bridge) -> float | None:
    """What is left for the shareholders, or None while an item in between is unknown."""
    added = (bridge.cash, bridge.investments)
    subtracted = (bridge.debt, bridge.preferred_stock, bridge.outside_owners)
    total = enterprise_value
    for sign, amounts in ((1, added), (-1, subtracted)):
        for amount in amounts:
            if amount is None:
                return None
            total += sign * amount
    return total


# ------------------------------------------------------------------------------ limits


def _check(a: Assumptions, bridge: Bridge) -> None:
    numbers = (
        a.base_revenue,
        *a.revenue_growth,
        *a.ebit_margin,
        a.tax_rate,
        a.depreciation_rate,
        a.capex_rate,
        a.working_capital_rate,
        a.wacc,
        a.terminal_growth,
        a.terminal_depreciation_share,
    )
    if not all(math.isfinite(number) for number in numbers):
        raise DcfInputError("Every assumption has to be a number.")
    if a.base_revenue <= 0:
        raise DcfInputError("The model needs revenue to start from.")
    if not 1 <= len(a.revenue_growth) <= MAX_YEARS:
        raise DcfInputError(f"The projection can cover 1 to {MAX_YEARS} years.")
    if len(a.ebit_margin) != len(a.revenue_growth):
        raise DcfInputError("Growth and margin need one value for every projected year.")
    for growth in a.revenue_growth:
        _within("Revenue growth", growth, -0.9, 3)
    for margin in a.ebit_margin:
        _within("The operating margin", margin, -100, 1)
    _within("The tax rate", a.tax_rate, 0, 0.6)
    _within("Depreciation and amortization", a.depreciation_rate, 0, 1)
    _within("Capital expenditures", a.capex_rate, 0, 100)
    _within("Working capital", a.working_capital_rate, -1, 1)
    _within("The discount rate (WACC)", a.wacc, 0.01, 0.5)
    _within("Terminal growth", a.terminal_growth, -0.1, 0.1)
    _within("Terminal D&A as a share of capital expenditures", a.terminal_depreciation_share, 0, 3)
    if a.terminal_growth >= a.wacc:
        raise DcfInputError(
            "Terminal growth has to be lower than the discount rate (WACC). Otherwise the "
            "company's value would be infinite."
        )
    if bridge.diluted_shares is not None and bridge.diluted_shares <= 0:
        raise DcfInputError("The number of shares has to be above zero.")
    amounts = {
        "Cash": bridge.cash,
        "Investments": bridge.investments,
        "Debt": bridge.debt,
        "Preferred stock": bridge.preferred_stock,
    }
    known = (*amounts.values(), bridge.outside_owners, bridge.diluted_shares)
    if not all(math.isfinite(amount) for amount in known if amount is not None):
        raise DcfInputError("Every amount has to be a number.")
    for label, amount in amounts.items():  # outside owners' share can be negative after losses
        if amount is not None and amount < 0:
            raise DcfInputError(f"{label} can't be negative.")


def _within(label: str, value: float, lowest: float, highest: float) -> None:
    if not lowest - 1e-12 <= value <= highest + 1e-12:
        raise DcfInputError(f"{label} has to be between {lowest:,.0%} and {highest:,.0%}.")
