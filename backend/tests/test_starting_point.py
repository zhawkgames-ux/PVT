"""Starting assumptions derived from reported figures."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from app.finance.dcf import value_company
from app.finance.starting_point import NoStartingPoint, StartingPoint, derive_starting_point
from app.financials.facts import read_company_facts
from app.financials.periods import PERIOD_TAGS, build_history
from app.financials.rules import RULE_TAGS
from app.financials.statements import annual_statements, quarterly_statements
from app.financials.valuation_items import VALUATION_TAGS
from tests.builders import ReportBuilder, annual, document, quarterly

FIXTURES = Path(__file__).parent / "fixtures" / "companyfacts"
M = 1_000_000
PRETAX = (
    "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest"
)
CASH_FLOW = "NetCashProvidedByUsedInOperatingActivities"
CAPEX = "PaymentsToAcquirePropertyPlantAndEquipment"
DILUTED = "WeightedAverageNumberOfDilutedSharesOutstanding"


def start(*reports: ReportBuilder) -> StartingPoint:
    return read(document(*reports))


def read(content: dict[str, Any]) -> StartingPoint:
    tags = RULE_TAGS | PERIOD_TAGS | VALUATION_TAGS
    history = build_history(read_company_facts([("0000000001", content)], tags))
    return derive_starting_point(annual_statements(history), quarterly_statements(history), history)


def year(number: int, revenue: float, *, form: str = "10-K", **changes: float | None) -> Any:
    """A year with a margin of 20%, a tax rate of 25%, D&A of 5% and capex of 6%."""
    flows = {
        "Revenues": revenue,
        "OperatingIncomeLoss": revenue * 0.20,
        PRETAX: revenue * 0.20,
        "IncomeTaxExpenseBenefit": revenue * 0.05,
        "NetIncomeLoss": revenue * 0.15,
        "DepreciationDepletionAndAmortization": revenue * 0.05,
        CASH_FLOW: revenue * 0.20,
        CAPEX: revenue * 0.06,
        **changes,
    }
    present = {tag: value * M for tag, value in flows.items() if value is not None}
    report = annual(f"{number}-12-31", start=f"{number}-01-01", form=form).flows(**present)
    report.balances(
        Assets=2_000 * M,
        CashAndCashEquivalentsAtCarryingValue=100 * M,
        LongTermDebtNoncurrent=300 * M,
        LongTermDebtCurrent=20 * M,
        MarketableSecuritiesCurrent=40 * M,
        AccountsReceivableNetCurrent=revenue * 0.12 * M,
        AccountsPayableCurrent=revenue * 0.04 * M,
        MinorityInterest=7 * M,
    )
    return report.shares(CommonStockSharesOutstanding=50 * M, **{DILUTED: 51 * M})


def steady_years(**changes: float | None) -> list[ReportBuilder]:
    """Four years of 10% growth: 1,000 to 1,331."""
    return [
        year(2022 + index, revenue, **changes)
        for index, revenue in enumerate((1_000, 1_100, 1_210, 1_331))
    ]


def test_every_value_comes_from_the_reports() -> None:
    result = start(*steady_years())

    assert result.base_revenue.value == 1_331 * M
    assert result.revenue_growth[5] == (0.10, 0.081, 0.062, 0.044, 0.025)
    assert (result.revenue_growth[10][0], result.revenue_growth[10][-1]) == (0.10, 0.025)
    rates = (
        result.ebit_margin,
        result.tax_rate,
        result.depreciation_rate,
        result.capex_rate,
        result.working_capital_rate,
    )
    assert [rate.value for rate in rates] == [0.20, 0.25, 0.05, 0.06, 0.08]
    assert "average of FY2023, FY2024 and FY2025" in result.ebit_margin.explanation
    bridge = result.bridge()
    assert (bridge.cash, bridge.investments, bridge.debt) == (100 * M, 40 * M, 320 * M)
    assert (bridge.preferred_stock, bridge.outside_owners) == (0, 7 * M)
    assert bridge.diluted_shares == 51 * M
    assert "Counted as zero" in result.preferred_stock.explanation
    assert [past.label for past in result.history] == ["FY2023", "FY2024", "FY2025"]
    assert result.history[-1].growth == pytest.approx(0.10)


def test_what_reports_cannot_tell_is_labelled_as_general() -> None:
    result = start(*steady_years())
    general = (result.wacc, result.terminal_growth, result.terminal_depreciation_share)
    assert {value.kind for value in general} == {"general"}


def test_the_starting_point_can_be_valued() -> None:
    result = start(*steady_years())
    assumptions = result.assumptions()
    assert assumptions is not None
    assert (value_company(assumptions, result.bridge()).value_per_share or 0) > 0


def test_extreme_growth_is_limited_and_says_so() -> None:
    result = start(year(2024, 100), year(2025, 300))
    assert result.revenue_growth[5][0] == 0.25
    assert "(200.0%), limited to 25%" in result.growth_explanation.explanation


def test_one_year_is_not_enough_for_growth() -> None:
    result = start(year(2025, 300))
    assert result.growth_explanation.kind == "general"
    assert set(result.revenue_growth[5]) == {0.025}


def test_a_missing_operating_income_has_to_be_entered() -> None:
    result = start(*steady_years(OperatingIncomeLoss=None))
    assert (result.ebit_margin.value, result.ebit_margin.kind) == (None, "missing")
    assert "income before tax was 20.0% of revenue" in result.ebit_margin.explanation
    assert result.assumptions() is None


def test_uneven_margins_get_a_caution() -> None:
    writedown = year(2025, 1_331, OperatingIncomeLoss=-100)
    result = start(*steady_years()[:3], writedown)
    caution = result.ebit_margin.notes[0]
    assert caution.level == "caution"
    assert "from -7.5% to 20.0%" in caution.text


@pytest.mark.parametrize(
    ("tax", "reason"), [(1, "rate of 0.4% is unusual"), (None, "no complete tax figures")]
)
def test_an_unusable_tax_rate_is_replaced_by_the_general_one(
    tax: float | None, reason: str
) -> None:
    result = start(*steady_years(IncomeTaxExpenseBenefit=tax))
    assert (result.tax_rate.value, result.tax_rate.kind) == (0.21, "general")
    assert reason in result.tax_rate.explanation


def test_debt_that_is_not_reported_stays_unknown() -> None:
    report = annual("2025-12-31", start="2025-01-01").flows(
        Revenues=100 * M, NetIncomeLoss=10 * M, OperatingIncomeLoss=15 * M, **{CASH_FLOW: 9 * M}
    )
    report.balances(Assets=200 * M, CashAndCashEquivalentsAtCarryingValue=10 * M)
    result = start(report)
    assert (result.debt.value, result.debt.kind) == (None, "missing")
    assert "or 0 if there is none" in result.debt.explanation
    assert (result.diluted_shares.value, result.capex_rate.value) == (None, None)


def test_foreign_companies_get_a_note_about_depositary_shares() -> None:
    result = start(year(2025, 300, form="20-F"))
    assert "depositary shares" in result.diluted_shares.notes[-1].text


def _quarters_of(number: int, revenue: float) -> list[ReportBuilder]:
    """Three quarterly reports, each with year-to-date and three-month columns."""
    spans = ((1, "03-31"), (4, "06-30"), (7, "09-30"))
    reports = []
    for count, (month, end) in enumerate(spans, start=1):
        report = quarterly(f"{number}-{end}", start=f"{number}-{month:02}-01")
        for first, months in {(f"{number}-{month:02}-01", 1), (f"{number}-01-01", count)}:
            report.flows(
                start=first,
                Revenues=revenue * months * M,
                NetIncomeLoss=revenue * 0.15 * months * M,
                OperatingIncomeLoss=revenue * 0.20 * months * M,
            )
        report.flows(start=f"{number}-01-01", **{CASH_FLOW: revenue * 0.2 * count * M})
        report.balances(
            Assets=2_000 * M,
            CashAndCashEquivalentsAtCarryingValue=(100 + count) * M,
            LongTermDebtNoncurrent=250 * M,
            LongTermDebtCurrent=0,
        )
        report.shares(**{DILUTED: 49 * M})
        reports.append(report)
    return reports


def test_newer_quarters_move_the_base_and_the_balance_sheet_together() -> None:
    reports = [
        *steady_years(),
        *_quarters_of(2025, 300),  # so the fourth quarter is 1,331 - 900 = 431
        *_quarters_of(2026, 400)[:2],
    ]
    result = start(*reports)
    assert result.basis.label == "Q2 FY2026"
    assert result.base_revenue.value == pytest.approx((300 + 431 + 400 + 400) * M)
    assert result.base_label == "last four quarters, to Q2 FY2026"
    assert (result.cash.value, result.debt.value) == (102 * M, 250 * M)
    assert result.diluted_shares.value == 49 * M
    assert len(result.history) == 4
    assert result.ebit_margin.explanation.endswith("FY2023, FY2024 and FY2025.")


def test_companies_the_model_does_not_suit() -> None:
    bank = year(2025, 300, Revenues=None, InterestIncomeExpenseNet=200, NoninterestIncome=100)
    with pytest.raises(NoStartingPoint, match="doesn't suit banks"):
        start(bank)
    with pytest.raises(NoStartingPoint, match="no revenue yet"):
        start(year(2025, 300, Revenues=None))


def test_apple_and_walmart_against_their_printed_balance_sheets() -> None:
    """In millions, from the 10-Ks for FY2025 (Apple) and FY2026 (Walmart)."""
    apple = read(json.loads((FIXTURES / "AAPL.json").read_text()))
    assert apple.basis.label == "FY2025"
    assert apple.base_revenue.value == 416_161 * M
    assert apple.cash.value == 35_934 * M
    assert apple.investments.value == (18_763 + 77_723) * M  # marketable securities
    assert apple.debt.value == (7_979 + 12_350 + 78_328) * M
    assert (apple.preferred_stock.value, apple.outside_owners.value) == (0, 0)
    assert apple.diluted_shares.value == 15_004_697_000
    # Receivables 39,777 + inventories 5,718 - payables 69,860, over revenue
    assert apple.working_capital_rate.value == round(-24_365 / 416_161, 3)

    walmart = read(json.loads((FIXTURES / "WMT.json").read_text()))
    assert walmart.cash.value == 10_727 * M
    assert walmart.outside_owners.value == (6_270 + 293) * M  # one of them redeemable
    assert walmart.diluted_shares.value == 8_022 * M
    assert walmart.working_capital_rate.value == round((11_172 + 58_851 - 63_061) / 713_163, 3)
