"""Comparable companies: what the market pays for similar businesses, applied to one company.

Two kinds of multiples
* Enterprise value multiples compare the whole business with revenue, EBITDA or EBIT. All three
  come before interest, so they belong to lenders and owners together, just as the enterprise
  value does.
* Equity multiples compare the shareholders' part with net income or book equity, which are theirs
  alone.

A multiple is only calculated when it says something. Dividing by a loss gives a negative number
that looks cheap but isn't, so it's "not meaningful" and stays out of the statistics.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

import numpy as np

from app.finance.dcf import Bridge, Remark, equity_value_of

MultipleId = Literal["ev_revenue", "ev_ebitda", "ev_ebit", "price_earnings", "price_book"]
MULTIPLE_IDS: tuple[MultipleId, ...] = (
    "ev_revenue",
    "ev_ebitda",
    "ev_ebit",
    "price_earnings",
    "price_book",
)
_OF_ENTERPRISE_VALUE = ("ev_revenue", "ev_ebitda", "ev_ebit")
_OF_PROFIT = ("ev_ebitda", "ev_ebit", "price_earnings")
_MEASURE_NAMES: dict[MultipleId, str] = {
    "ev_revenue": "Revenue",
    "ev_ebitda": "EBITDA",
    "ev_ebit": "EBIT",
    "price_earnings": "Net income",
    "price_book": "Book equity",
}

HIGHEST_PROFIT_MULTIPLE = 100  # above it, profit is close to zero and the multiple says little
LOWEST_PRICE_TO_BOOK = 0.03  # below it, price and share count almost certainly don't match
FEW_PEERS = 4  # fewer than this make quartiles and medians shaky


@dataclass(frozen=True, slots=True)
class Figures:
    """Twelve months of results and the latest balance sheet. None means unknown."""

    revenue: float | None
    ebitda: float | None
    ebit: float | None
    net_income: float | None
    book_equity: float | None
    bridge: Bridge
    is_financial: bool = False  # for a bank, debt is raw material and EV has no meaning

    def measure(self, multiple_id: MultipleId) -> float | None:
        return {
            "ev_revenue": self.revenue,
            "ev_ebitda": self.ebitda,
            "ev_ebit": self.ebit,
            "price_earnings": self.net_income,
            "price_book": self.book_equity,
        }[multiple_id]


@dataclass(frozen=True, slots=True)
class Multiple:
    value: float | None
    status: Literal["ok", "not_meaningful", "missing"]
    reason: str | None = None  # why there is no value


@dataclass(frozen=True, slots=True)
class MarketValue:
    equity: float | None  # the market capitalization
    enterprise: float | None
    multiples: Mapping[MultipleId, Multiple]
    problem: str | None = None  # why there is no market capitalization


@dataclass(frozen=True, slots=True)
class Statistics:
    """Of the peers that have a meaningful multiple."""

    count: int
    low: float  # a quarter of the peers are below it
    median: float
    mean: float
    high: float  # a quarter of the peers are above it


@dataclass(frozen=True, slots=True)
class ImpliedValue:
    """The company's value per share if the market paid the peers' multiples for it."""

    low: float | None
    median: float | None
    high: float | None
    reason: str | None = None  # why there is no value


def market_value(price: float | None, figures: Figures) -> MarketValue:
    shares = figures.bridge.diluted_shares
    if price is None:
        return _unknown("There is no share price.")
    if shares is None:
        return _unknown("The latest report has no usable share count.")
    equity = price * shares
    book = figures.book_equity
    if book is not None and book > 0 and equity < LOWEST_PRICE_TO_BOOK * book:
        return _unknown(
            f"The price times the number of shares is less than {LOWEST_PRICE_TO_BOOK:.0%} of "
            "book equity. They probably don't belong together, for example because of a stock "
            "split or several share classes."
        )
    enterprise = None if figures.is_financial else _enterprise_value(equity, figures.bridge)
    multiples = {
        multiple_id: _multiple(multiple_id, equity, enterprise, figures)
        for multiple_id in MULTIPLE_IDS
    }
    return MarketValue(equity, enterprise, multiples)


def summarize(multiples: Sequence[Multiple]) -> Statistics | None:
    """Statistics of the meaningful multiples, or None when there are none."""
    values = [multiple.value for multiple in multiples if multiple.value is not None]
    if not values:
        return None
    low, median, high = np.percentile(values, [25, 50, 75])  # interpolates like Excel's QUARTILE
    return Statistics(
        len(values), float(low), float(median), math.fsum(values) / len(values), float(high)
    )


def implied_value(
    multiple_id: MultipleId, statistics: Statistics | None, figures: Figures
) -> ImpliedValue:
    """Multiply the company's own figure by the peers' multiples and go on to the share."""
    if statistics is None:
        return _no_value("No peer has a meaningful multiple.")
    is_enterprise = multiple_id in _OF_ENTERPRISE_VALUE
    if is_enterprise and figures.is_financial:
        return _no_value("Enterprise value multiples don't suit banks and insurers.")
    measure = figures.measure(multiple_id)
    if measure is None:
        return _no_value(f"{_MEASURE_NAMES[multiple_id]} isn't available for this company.")
    if measure <= 0:
        return _no_value(f"{_MEASURE_NAMES[multiple_id]} isn't positive for this company.")
    shares = figures.bridge.diluted_shares
    if shares is None:
        return _no_value("The latest report has no usable share count.")

    def per_share(multiple: float) -> float | None:
        value: float | None = multiple * measure
        if is_enterprise:
            value = equity_value_of(multiple * measure, figures.bridge)
        return None if value is None else value / shares

    median = per_share(statistics.median)
    if median is None:
        return _no_value(_unknown_item(figures.bridge))
    return ImpliedValue(per_share(statistics.low), median, per_share(statistics.high))


def review_peers(target: Figures | None, peers: Sequence[Figures], usable: int) -> list[Remark]:
    """What to keep in mind about the group. ``usable`` is how many peers have a market value."""
    remarks = []
    if 0 < usable < FEW_PEERS:
        text = (
            f"Only {usable} {'peer has' if usable == 1 else 'peers have'} a market value. With "
            f"fewer than {FEW_PEERS}, a single unusual company can decide the result."
        )
        remarks.append(Remark("caution", text))
    if target is not None and any(peer.is_financial != target.is_financial for peer in peers):
        text = (
            "The group mixes banks or insurers with other companies. Their multiples mean "
            "different things, so compare like with like."
        )
        remarks.append(Remark("caution", text))
    return remarks


# --------------------------------------------------------------------------- internals


def _enterprise_value(equity: float, bridge: Bridge) -> float | None:
    """The way from the business to the shareholders, walked backwards."""
    between = equity_value_of(0, bridge)
    return None if between is None else equity - between


def _multiple(
    multiple_id: MultipleId, equity: float, enterprise: float | None, figures: Figures
) -> Multiple:
    name = _MEASURE_NAMES[multiple_id]
    value: float | None = equity
    if multiple_id in _OF_ENTERPRISE_VALUE:
        if figures.is_financial:
            text = (
                "Borrowing is the business of banks and insurers, so enterprise value says nothing."
            )
            return Multiple(None, "not_meaningful", text)
        if enterprise is None:
            return Multiple(None, "missing", _unknown_item(figures.bridge))
        if enterprise <= 0:
            text = "The company has more cash than its shares and debt are worth together."
            return Multiple(None, "not_meaningful", text)
        value = enterprise
    measure = figures.measure(multiple_id)
    if measure is None:
        return Multiple(None, "missing", f"{name} isn't available.")
    if measure <= 0:
        return Multiple(None, "not_meaningful", f"{name} isn't positive.")
    assert value is not None
    multiple = value / measure
    if multiple_id in _OF_PROFIT and multiple > HIGHEST_PROFIT_MULTIPLE:
        text = (
            f"{name} is close to zero, so the multiple would be above {HIGHEST_PROFIT_MULTIPLE}x."
        )
        return Multiple(None, "not_meaningful", text)
    return Multiple(multiple, "ok")


def _unknown_item(bridge: Bridge) -> str:
    item = "debt" if bridge.debt is None else "cash"
    return f"The latest report shows no {item}, so enterprise value is unknown."


def _unknown(problem: str) -> MarketValue:
    missing = {multiple_id: Multiple(None, "missing", problem) for multiple_id in MULTIPLE_IDS}
    return MarketValue(None, None, missing, problem)


def _no_value(reason: str) -> ImpliedValue:
    return ImpliedValue(None, None, None, reason)
