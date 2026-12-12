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
PRETAX = (
    "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest"
)
FULL = {
    "OperatingIncomeLoss": 30,
    PRETAX: 30,
    "IncomeTaxExpenseBenefit": 6,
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
        StockholdersEquity=110,
        MinorityInterest=10,
    )
    before = year(2024, Revenues=100, NetIncomeLoss=10).balances(
        Assets=280, CashAndCashEquivalentsAtCarryingValue=5, LongTermDebt=45, StockholdersEquity=90
    )
    result = ratios(before, latest)
    assert {name: cells[-1].value for name, cells in result.items()} == pytest.approx(
        {
            "revenue_growth": 125 / 100 - 1,
            "operating_margin": 30 / 125,
            "net_margin": 20 / 125,
            "ebitda": 30 + 8,
            "free_cash_flow": 33 - 12,
            "net_debt": 55 - 15,
            "tax_rate": 6 / 30,
            "return_on_equity": 20 / 100,
            "return_on_invested_capital": 30 * (1 - 0.2) / (50 + 105 - 10),
            "debt_to_equity": 55 / 110,
            "net_debt_to_ebitda": 40 / 38,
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
    for name in (
        "ebitda",
        "free_cash_flow",
        "net_debt",
        "return_on_invested_capital",
        "debt_to_equity",
        "net_debt_to_ebitda",
    ):
        assert result[name][0].value is None
        assert "bank" in (result[name][0].missing_reason or "")


def test_formulas_are_described() -> None:
    assert all(ratio.formula and ratio.meaning and ratio.inputs for ratio in RATIOS)


# ----------------------------------------------------------------- returns and leverage


def balance(report: ReportBuilder, equity: float = 100, debt: float = 50, cash: float = 10):
    return report.balances(
        Assets=300,
        StockholdersEquity=equity,
        LongTermDebt=debt,
        CashAndCashEquivalentsAtCarryingValue=cash,
    )


def two_years(*, equity=(100, 100), debt=50, cash=10, **amounts: float):
    """Ratios of 2025, with a balance sheet for 2024 and 2025."""
    result = ratios(
        balance(year(2024, Revenues=100, **FULL), equity[0], debt, cash),
        balance(year(2025, Revenues=100, **{**FULL, **amounts}), equity[1], debt, cash),
    )
    return {name: cells[-1] for name, cells in result.items()}


def test_a_return_needs_the_balance_sheet_of_the_year_before() -> None:
    result = ratios(balance(year(2025, Revenues=100, **FULL)))
    assert result["return_on_equity"][0].missing_reason == (
        "Can't be calculated without shareholders' equity a year earlier."
    )
    assert result["debt_to_equity"][0].value == 0.5


def test_inputs_are_listed_with_what_they_are() -> None:
    inputs = two_years(equity=(80, 120))["return_on_equity"].inputs
    assert [(i.metric_id, i.label, i.value) for i in inputs] == [
        ("net_income", "Net income", 20),
        ("shareholders_equity", "Average shareholders' equity", 100),
    ]


@pytest.mark.parametrize("equity", [(-100, -100), (50, -50)])
def test_no_return_on_negative_equity(equity: tuple[float, float]) -> None:
    """Two negatives would otherwise turn a loss into an excellent return."""
    result = two_years(equity=equity, NetIncomeLoss=-20)
    for name in ("return_on_equity", "debt_to_equity"):
        assert result[name].value is None
        assert "isn't positive" in (result[name].missing_reason or "")


def test_a_loss_gives_a_negative_return_on_equity() -> None:
    assert two_years(NetIncomeLoss=-20)["return_on_equity"].value == pytest.approx(-0.2)


@pytest.mark.parametrize(
    ("amounts", "reason"),
    [
        ({PRETAX: -10}, "profit before tax"),
        ({"IncomeTaxExpenseBenefit": -5}, "tax rate below 0%"),
        ({"IncomeTaxExpenseBenefit": 18}, "above 50%"),
        ({"cash": 200}, "more cash than capital"),
    ],
)
def test_when_return_on_invested_capital_means_nothing(
    amounts: dict[str, float], reason: str
) -> None:
    cell = two_years(**amounts)["return_on_invested_capital"]
    assert cell.value is None
    assert reason in (cell.missing_reason or "")


def test_more_cash_than_debt_gives_a_negative_multiple() -> None:
    assert two_years(cash=88)["net_debt_to_ebitda"].value == pytest.approx(-1)


def test_no_debt_multiple_without_positive_ebitda() -> None:
    cell = two_years(OperatingIncomeLoss=-30)["net_debt_to_ebitda"]
    assert cell.value is None
    assert "EBITDA isn't positive" in (cell.missing_reason or "")


def test_an_extreme_ratio_comes_with_an_explanation() -> None:
    """Buybacks have left AbbVie with hardly any equity."""
    usual, extreme = two_years(), two_years(equity=(1, 1))
    for name in ("return_on_equity", "debt_to_equity"):
        assert usual[name].notes == ()
        assert [(note.level, note.text[:7]) for note in extreme[name].notes] == [
            ("info", "Extreme")
        ]


def test_several_missing_inputs_are_listed_once() -> None:
    result = ratios(
        year(2024, Revenues=1, NetIncomeLoss=1), year(2025, Revenues=1, NetIncomeLoss=1)
    )
    assert result["return_on_equity"][-1].missing_reason == (
        "Can't be calculated without shareholders' equity."
    )
    assert result["net_debt_to_ebitda"][-1].missing_reason == (
        "Can't be calculated without total debt, cash and equivalents, operating income and "
        "depreciation and amortization."
    )


def test_a_caution_about_the_year_before_is_passed_on() -> None:
    before = year(2024, Revenues=100, **FULL).balances(
        Assets=300,
        StockholdersEquity=100,
        SeniorNotes=50,  # one line of debt: perhaps not all of it
        CashAndCashEquivalentsAtCarryingValue=10,
    )
    result = ratios(before, balance(year(2025, Revenues=100, **FULL)))
    cell = result["return_on_invested_capital"][-1]
    assert cell.value is not None
    assert [note.text for note in cell.notes] == [
        "Based on total debt a year earlier: see the caution there."
    ]


def test_quarterly_returns_need_four_quarters_in_a_row() -> None:
    """Without an annual report there is no fourth quarter, so nothing adds up to a year."""
    days = (("01-01", "03-31"), ("04-01", "06-30"), ("07-01", "09-30"))
    reports = [
        quarterly(f"{number}-{end}", f"{number}-{start}")
        .flows(Revenues=100, NetIncomeLoss=5)
        .balances(Assets=300, StockholdersEquity=100)
        for number in (2024, 2025)
        for start, end in days
    ]
    result = ratios(*reports, quarters=True)["return_on_equity"]
    assert all(cell.value is None for cell in result)
    assert "each of the last four quarters" in (result[-1].missing_reason or "")


def test_quarterly_returns_use_the_last_four_quarters() -> None:
    reports: list[ReportBuilder] = []
    for number in (2024, 2025):
        to_date = 0
        for quarter, (start, end) in enumerate(
            (("01-01", "03-31"), ("04-01", "06-30"), ("07-01", "09-30")), start=1
        ):
            income = 5 * quarter if number == 2025 else 4
            to_date += income
            report = quarterly(f"{number}-{end}", f"{number}-{start}")
            report.flows(Revenues=100, NetIncomeLoss=income)
            if quarter > 1:
                report.flows(start=f"{number}-01-01", Revenues=100 * quarter, NetIncomeLoss=to_date)
            reports.append(report.balances(Assets=300, StockholdersEquity=100 * quarter))
        full = year(number, Revenues=400, NetIncomeLoss=to_date + 7)
        reports.append(full.balances(Assets=300, StockholdersEquity=400))
    result = ratios(*reports, quarters=True)["return_on_equity"]
    second_quarter = result[5]
    assert second_quarter.period.label == "Q2 FY2025"
    assert second_quarter.value == pytest.approx((4 + 7 + 5 + 10) / 200)
    assert second_quarter.inputs[0].label == "Net income, last four quarters"
    assert result[-1].value == pytest.approx((5 + 10 + 15 + 7) / 400)
