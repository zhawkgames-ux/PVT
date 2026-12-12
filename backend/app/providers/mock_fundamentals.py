"""Mock financial data: FICTIONAL reports of the demo companies, for offline use and for tests.

The same rules as in mock.py apply: invented companies, never stored, always labelled. Nothing
here comes from a real filing, and nothing here may ever stand in for a real company's figures.

The documents have the layout of the SEC's Company Facts file, so they go through exactly the
same code as real data. Between them they show the cases the app has to handle: a bank without
operating income, a company without revenue, and one without debt.
"""

from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from app.providers.base import CompanyRecord, ProviderNotFoundError
from app.providers.mock import MOCK_INFO

_YEARS = range(2020, 2026)  # fiscal years equal calendar years
_QUARTER_SHARES = (0.23, 0.24, 0.25, 0.28)  # how a year's income spreads over its quarters
_QUARTER_ENDS = ((3, 31), (6, 30), (9, 30), (12, 31))
_MILLION = 1_000_000
_TAX_RATE = 0.21


@dataclass(frozen=True, slots=True)
class _Profile:
    """Amounts for 2020 in millions of fictional US dollars, and how they develop."""

    revenue: int
    growth: float  # per year
    net_margin: float  # share of revenue
    shares: int
    cash: int
    debt: int = 0
    operating_margin: float | None = None  # None: the company doesn't report it
    depreciation: float = 0.04  # share of revenue
    capital_spending: float = 0.05
    is_bank: bool = False
    yearly_loss: int = 0  # for a company without revenue


_PROFILES = {
    "DEMO1": _Profile(1_200, 0.22, 0.12, 250, cash=900, operating_margin=0.16),
    "DEMO2": _Profile(8_400, 0.03, 0.10, 600, cash=700, debt=3_100, operating_margin=0.15),
    "DEMO3": _Profile(15_000, 0.05, 0.08, 420, cash=1_300, debt=5_200, operating_margin=0.12),
    "DEMO4": _Profile(2_100, 0.04, 0.27, 180, cash=3_400, debt=1_500, is_bank=True),
    "DEMO5": _Profile(
        6_300,
        0.06,
        0.09,
        510,
        cash=250,
        debt=4_800,
        operating_margin=0.17,
        depreciation=0.11,
        capital_spending=0.14,
    ),
    "DEMO6": _Profile(0, 0.0, 0.0, 95, cash=640, yearly_loss=140),
}


class MockFundamentalsProvider:
    """FundamentalsProvider that invents reports for the demo companies."""

    info = MOCK_INFO

    def filer_ids(self, company: CompanyRecord) -> tuple[str, ...]:
        return (company.ticker,)

    def company_facts_url(self, filer_id: str) -> None:
        return None

    def fetch_company_facts(self, filer_id: str) -> bytes:
        profile = _PROFILES.get(filer_id)
        if profile is None:
            raise ProviderNotFoundError(f"There is no mock data for {filer_id}.")
        return json.dumps(_document(filer_id, profile)).encode()


def _document(ticker: str, profile: _Profile) -> dict[str, Any]:
    entries: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for year in _YEARS:
        for quarter in (1, 2, 3, 4):  # the fourth stands for the annual report
            end = date(year, *_QUARTER_ENDS[quarter - 1])
            filing = {
                "accn": f"{ticker}-{year}-{quarter}",
                "fy": year,
                "fp": "FY" if quarter == 4 else f"Q{quarter}",
                "form": "10-K" if quarter == 4 else "10-Q",
                "filed": (end + timedelta(days=45)).isoformat(),
                "end": end.isoformat(),
            }
            elapsed = sum(_QUARTER_SHARES[:quarter])
            for tag, yearly in _yearly_flows(profile, year).items():
                amount = round(yearly * elapsed) * _MILLION
                start = date(year, 1, 1).isoformat()
                entries[tag, "USD"].append({**filing, "start": start, "val": amount})
            for tag, unit, balance in _balances(profile, year - 2020 + quarter / 4):
                entries[tag, unit].append({**filing, "val": round(balance) * _MILLION})

    tags: dict[str, Any] = defaultdict(lambda: {"units": {}})
    for (tag, unit), values in entries.items():
        tags[tag]["units"][unit] = values
    return {"cik": 0, "entityName": f"{ticker} (fictional)", "facts": {"us-gaap": tags}}


def _yearly_flows(profile: _Profile, year: int) -> dict[str, float]:
    revenue = profile.revenue * (1 + profile.growth) ** (year - 2020)
    net_income = revenue * profile.net_margin - profile.yearly_loss
    pretax_income = net_income / (1 - _TAX_RATE) if net_income > 0 else net_income
    depreciation = revenue * profile.depreciation
    flows = {
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxes"
        "ExtraordinaryItemsNoncontrollingInterest": pretax_income,
        "IncomeTaxExpenseBenefit": pretax_income - net_income,
        "NetIncomeLoss": net_income,
        "NetCashProvidedByUsedInOperatingActivities": net_income + depreciation,
    }
    if profile.is_bank:
        flows |= {"InterestIncomeExpenseNet": revenue * 0.7, "NoninterestIncome": revenue * 0.3}
    elif revenue:
        flows["Revenues"] = revenue
    if revenue:
        flows["DepreciationDepletionAndAmortization"] = depreciation
        flows["PaymentsToAcquirePropertyPlantAndEquipment"] = revenue * profile.capital_spending
    if profile.operating_margin is not None:
        flows["OperatingIncomeLoss"] = revenue * profile.operating_margin
        if profile.debt:
            flows["InterestExpense"] = flows["OperatingIncomeLoss"] - pretax_income
    elif profile.yearly_loss:
        flows["OperatingIncomeLoss"] = -profile.yearly_loss
    return flows


def _balances(profile: _Profile, years: float) -> list[tuple[str, str, float]]:
    """Amounts at the end of a quarter, ``years`` after the start of 2020."""
    assets = profile.revenue * 1.4 + profile.cash * 2
    balances = [
        ("Assets", "USD", assets),
        ("StockholdersEquity", "USD", assets * (0.35 + 0.02 * years)),
        ("CashAndCashEquivalentsAtCarryingValue", "USD", profile.cash * (1 + 0.02 * years)),
        ("CommonStockSharesOutstanding", "shares", profile.shares * (1 - 0.01 * years)),
    ]
    if profile.debt:
        balances += [
            ("LongTermDebtCurrent", "USD", profile.debt * 0.1),
            ("LongTermDebtNoncurrent", "USD", profile.debt * (0.9 + 0.01 * years)),
        ]
    return balances
