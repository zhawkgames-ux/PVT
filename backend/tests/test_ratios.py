"""Figures calculated from the standard metrics."""

from __future__ import annotations

import pytest

from app.financials.facts import read_company_facts
from app.financials.periods import PERIOD_TAGS, build_history
from app.financials.ratios import RATIOS, RatioCell, calculate_ratios
from app.financials.rules import RULE_TAGS
from app.financials.statements import annual_statements, quarterly_statements
from tests.builders import ReportBuilder, annual, document, quarterly

CASH_FLOW = "NetCashProvidedByUsedInOperatingActivities"
CAPEX = "PaymentsToAcquirePropertyPlantAndEquipment"
FULL = {
    "OperatingIncomeLoss": 30,
    "NetIncomeLoss": 20,
    "DepreciationDepletionAndAmortization": 8,
    CASH_FLOW: 33,
    CAPEX: 12,
}


def ratios(*reports: ReportBuilder, quarters: bool = False) -> dict[str, tuple[RatioCell, ...]]:
    documents = [("0000000001", document(*reports))]
    history = build_history(read_company_facts(documents, RULE_TAGS | PERIOD_TAGS))
    statements = quarterly_statements(history) if quarters else annual_statements(history)
    return dict(calculate_ratios(statements, history))


def year(number: int, **amounts: float) -> ReportBuilder:
    return annual(f"{number}-12-31", start=f"{number}-01-01").flows(**amounts)


def test_every_formula() -> None:
    latest = year(2025, Revenues=125, **FULL).balances(
        Assets=300,
        CashAndCashEquivalentsAtCarryingValue=15,
        LongTermDebtCurrent=5,
        LongTermDebtNoncurrent=50,
    )
    result = ratios(year(2024, Revenues=100, NetIncomeLoss=10), latest)
    assert {name: cells[-1].value for name, cells in result.items()} == pytest.approx(
        {
            "revenue_growth": 125 / 100 - 1,
            "operating_margin": 30 / 125,
            "net_margin": 20 / 125,
            "ebitda": 30 + 8,
            "free_cash_flow": 33 - 12,
            "net_debt": 55 - 15,
        }
    )
    assert all(cells[-1].missing_reason is None for cells in result.values())


def test_a_missing_input_makes_the_result_missing_and_names_it() -> None:
    result = ratios(year(2025, Revenues=100, NetIncomeLoss=10))
    ebitda = result["ebitda"][0]
    assert ebitda.value is None
    assert ebitda.missing_reason == (
        "Can't be calculated without operating income and depreciation and amortization."
    )


def test_growth_needs_the_year_before() -> None:
    """After a gap, growth over two years must not pass for growth over one."""
    result = ratios(
        year(2022, Revenues=50, NetIncomeLoss=5),
        year(2024, Revenues=100, NetIncomeLoss=10),
        year(2025, Revenues=110, NetIncomeLoss=10),
    )["revenue_growth"]
    assert [cell.value for cell in result] == [None, None, pytest.approx(0.10)]
    assert "a year earlier" in (result[1].missing_reason or "")


@pytest.mark.parametrize("revenue", [0, -5])
def test_no_margin_without_positive_revenue(revenue: float) -> None:
    result = ratios(year(2025, Revenues=revenue, NetIncomeLoss=-10))
    margin = result["net_margin"][0]
    assert margin.value is None
    assert "isn't positive" in (margin.missing_reason or "")


def test_a_loss_gives_a_negative_margin() -> None:
    result = ratios(year(2025, Revenues=100, NetIncomeLoss=-25))
    assert result["net_margin"][0].value == pytest.approx(-0.25)


def test_quarterly_growth_compares_with_the_same_quarter_a_year_earlier() -> None:
    reports = []
    for number, revenue in ((2024, 40), (2025, 50)):
        first = quarterly(f"{number}-03-31", f"{number}-01-01")
        second = quarterly(f"{number}-06-30", f"{number}-04-01")
        reports += [
            first.flows(Revenues=revenue, NetIncomeLoss=1),
            second.flows(Revenues=99, NetIncomeLoss=1).flows(
                start=f"{number}-01-01", Revenues=99 + revenue, NetIncomeLoss=2
            ),
        ]
    result = ratios(*reports, quarters=True)["revenue_growth"]
    assert [cell.value for cell in result] == [None, None, pytest.approx(0.25), pytest.approx(0.0)]


def test_a_caution_is_passed_on() -> None:
    """Debt added up from separate lines is uncertain, and so is everything built on it."""
    report = year(2025, Revenues=100, NetIncomeLoss=10)
    report.balances(Assets=300, CashAndCashEquivalentsAtCarryingValue=15, SeniorNotes=50)
    net_debt = ratios(report)["net_debt"][0]
    assert net_debt.value == 35
    assert [(note.level, note.text) for note in net_debt.notes] == [
        ("caution", "Based on total debt: see the caution there.")
    ]


def test_some_figures_mean_nothing_for_a_bank() -> None:
    report = year(2025, InterestIncomeExpenseNet=70, NoninterestIncome=30, **FULL)
    result = ratios(report.balances(Assets=900, CashAndCashEquivalentsAtCarryingValue=15))
    assert result["net_margin"][0].value == pytest.approx(0.20)
    for name in ("ebitda", "free_cash_flow", "net_debt"):
        assert result[name][0].value is None
        assert "bank" in (result[name][0].missing_reason or "")


def test_formulas_are_described() -> None:
    assert all(ratio.formula and ratio.inputs for ratio in RATIOS)
