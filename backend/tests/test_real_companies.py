"""Real SEC data must give the figures printed in the companies' own reports.

The fixtures are trimmed copies of the SEC's files (fixtures/README.md). The expected amounts were
read from the statements in each report, the way a person would check them. They are in millions,
and sums show the lines that were added.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import NamedTuple

import pytest

from app.financials.checks import check_statements
from app.financials.facts import CompanyFacts, read_company_facts
from app.financials.periods import PERIOD_TAGS, History, build_history
from app.financials.ratios import calculate_ratios
from app.financials.rules import RULE_TAGS
from app.financials.statements import Cell, Statements, annual_statements, quarterly_statements

FIXTURES = Path(__file__).parent / "fixtures" / "companyfacts"


class Report(NamedTuple):
    ticker: str
    year: str
    accession: str
    printed: dict[str, float | None]  # None: the report has no such line


APPLE = Report(
    ticker="AAPL",
    year="FY2025",
    accession="0000320193-25-000079",
    printed={
        "revenue": 416_161,
        "operating_income": 133_050,
        "pretax_income": 132_729,
        "income_tax": 20_719,
        "net_income": 112_010,
        "depreciation_and_amortization": 11_698,
        "operating_cash_flow": 111_482,
        "capital_expenditures": 12_715,
        "cash": 35_934,
        "debt": 7_979 + 12_350 + 78_328,
        "shareholders_equity": 73_733,
        "total_equity": 73_733,
        "shares_outstanding": 14_773.260,
    },
)
JPMORGAN = Report(  # a bank: no operating income, and cash includes deposits with other banks
    ticker="JPM",
    year="FY2025",
    accession="0001628280-26-008131",
    printed={
        "revenue": 182_447,
        "operating_income": None,
        "pretax_income": 72_595,
        "income_tax": 15_547,
        "net_income": 57_048,
        "depreciation_and_amortization": 8_821,
        "operating_cash_flow": -147_782,
        "capital_expenditures": None,
        "cash": 21_742 + 321_596,
        "debt": 64_776 + 435_206,
        "shareholders_equity": 362_438,
        "total_equity": 362_438,
        "shares_outstanding": 2_696.2,
    },
)
WALMART = Report(  # the year ends in January, and membership fees come on top of net sales
    ticker="WMT",
    year="FY2026",
    accession="0000104169-26-000055",
    printed={
        "revenue": 706_413 + 6_750,
        "operating_income": 29_825,
        "pretax_income": 29_469,
        "income_tax": 7_199,
        "net_income": 21_893,
        "depreciation_and_amortization": 14_203,
        "operating_cash_flow": 41_565,
        "capital_expenditures": 26_642,
        "cash": 10_727,
        "debt": 6_596 + 3_542 + 34_624,
        "shareholders_equity": 99_617,
        "total_equity": 105_887,  # with the outside owners of Walmex and Flipkart
        "shares_outstanding": 7_972.402501,  # cover page
    },
)
IBM = Report(  # no operating income line, and depreciation apart from amortization
    ticker="IBM",
    year="FY2021",
    accession="0001558370-22-001584",
    printed={
        "revenue": 57_350,
        "operating_income": None,
        "pretax_income": 4_837,
        "income_tax": 124,
        "net_income": 5_743,
        "depreciation_and_amortization": 3_888 + 2_529,
        "operating_cash_flow": 12_796,
        "capital_expenditures": 2_062,
        "cash": 6_650,
        "debt": 6_787 + 44_917,
        "shareholders_equity": 18_901,
        "total_equity": 18_996,
        "shares_outstanding": 2_248.577848 - 1_350.509249,
    },
)
ASML = Report(  # a foreign company: form 20-F, in euros
    ticker="ASML",
    year="FY2025",
    accession="0001628280-26-011378",
    printed={
        "revenue": 32_667.3,
        "operating_income": 11_301.4,
        "pretax_income": 11_406.1,
        "income_tax": 2_013.4,
        "net_income": 9_609.4,
        "depreciation_and_amortization": 1_025.9,
        "operating_cash_flow": 12_658.5,
        "capital_expenditures": 1_573.6,
        "cash": 12_916.0,
        "debt": 1_681.9 + 2_709.0,
        "shareholders_equity": 19_612.2,
        "total_equity": 19_612.2,
        "shares_outstanding": 385.417665,
    },
)
REPORTS = (APPLE, JPMORGAN, WALMART, IBM, ASML)


def read(ticker: str) -> tuple[CompanyFacts, History]:
    payload = json.loads((FIXTURES / f"{ticker}.json").read_text())
    company = read_company_facts([(f"{payload['cik']:010d}", payload)], RULE_TAGS | PERIOD_TAGS)
    return company, build_history(company)


def cell(statements: Statements, metric: str, label: str) -> Cell:
    position = [period.label for period in statements.periods].index(label)
    return statements.rows[metric][position]


@pytest.mark.parametrize(
    ("report", "metric"),
    [pytest.param(r, metric, id=f"{r.ticker}-{metric}") for r in REPORTS for metric in r.printed],
)
def test_annual_figures(report: Report, metric: str) -> None:
    _, history = read(report.ticker)
    figure = cell(annual_statements(history), metric, report.year)
    printed = report.printed[metric]
    if printed is None:
        assert figure.value is None
        assert figure.missing_reason
        return
    assert figure.value is not None
    assert figure.value / 1_000_000 == pytest.approx(printed, abs=0.001)
    assert {part.fact.filing.accession for part in figure.parts} == {report.accession}


def test_every_metric_is_covered() -> None:
    _, history = read("AAPL")
    assert all(set(report.printed) == set(annual_statements(history).rows) for report in REPORTS)


def test_currencies() -> None:
    assert {ticker: read(ticker)[0].currency for ticker in ("AAPL", "ASML")} == {
        "AAPL": "USD",
        "ASML": "EUR",
    }


def test_walmart_names_a_year_after_the_january_it_ends_in() -> None:
    _, history = read("WMT")
    assert (history.years[-1].label, history.years[-1].end) == ("FY2026", date(2026, 1, 31))


# Apple prints three-month columns for income only. Its cash flow statement runs from the start of
# the year, and the fourth quarter isn't printed at all: those are differences between two reports.
APPLE_QUARTERS = {
    "revenue": (124_300, 95_359, 94_036, 416_161 - 313_695),
    "operating_income": (42_832, 29_589, 28_202, 133_050 - 100_623),
    "pretax_income": (42_584, 29_310, 28_031, 132_729 - 99_925),
    "income_tax": (6_254, 4_530, 4_597, 20_719 - 15_381),
    "net_income": (36_330, 24_780, 23_434, 112_010 - 84_544),
    "depreciation_and_amortization": (3_080, 5_741 - 3_080, 8_571 - 5_741, 11_698 - 8_571),
    "operating_cash_flow": (29_935, 53_887 - 29_935, 81_754 - 53_887, 111_482 - 81_754),
    "capital_expenditures": (2_940, 6_011 - 2_940, 9_473 - 6_011, 12_715 - 9_473),
    "cash": (30_299, 28_162, 36_269, 35_934),
    "debt": (1_995 + 10_848 + 83_956, 5_982 + 13_638 + 78_566, 9_923 + 9_345 + 82_430, 98_657),
    "shareholders_equity": (66_758, 66_796, 65_830, 73_733),
    "total_equity": (66_758, 66_796, 65_830, 73_733),
    "shares_outstanding": (15_040.731, 14_939.315, 14_856.722, 14_773.260),
}


@pytest.mark.parametrize("metric", APPLE_QUARTERS)
def test_quarterly_figures(metric: str) -> None:
    _, history = read("AAPL")
    statements = quarterly_statements(history)
    values = [cell(statements, metric, f"Q{number} FY2025").value for number in (1, 2, 3, 4)]
    assert values == [pytest.approx(amount * 1e6, abs=1) for amount in APPLE_QUARTERS[metric]]


def test_apple_returns_calculated_by_hand() -> None:
    """From the two balance sheets and the income statement printed in the FY2025 report."""
    _, history = read("AAPL")
    ratios = calculate_ratios(annual_statements(history), history)
    equity = (73_733 + 56_950) / 2
    debt = (7_979 + 12_350 + 78_328 + 9_967 + 10_912 + 85_750) / 2
    cash = (35_934 + 29_943) / 2
    after_tax = 133_050 * (1 - 20_719 / 132_729)
    expected = {
        "tax_rate": 20_719 / 132_729,
        "return_on_equity": 112_010 / equity,
        "return_on_invested_capital": after_tax / (debt + equity - cash),
        "debt_to_equity": 98_657 / 73_733,
        "net_debt_to_ebitda": (98_657 - 35_934) / (133_050 + 11_698),
    }
    assert {name: ratios[name][-1].value for name in expected} == pytest.approx(expected)


def test_a_fourth_quarter_uses_the_whole_year() -> None:
    _, history = read("AAPL")
    years = calculate_ratios(annual_statements(history), history)["net_debt_to_ebitda"]
    quarters = calculate_ratios(quarterly_statements(history), history)["net_debt_to_ebitda"]
    assert quarters[-1].period.quarter == 4
    assert quarters[-1].value == pytest.approx(years[-1].value)


def test_restated_figures() -> None:
    """After spinning off Kyndryl, IBM left that business out of its 2020 revenue and cash."""
    _, history = read("IBM")
    statements = annual_statements(history)

    for metric, first_printed, printed_a_year_later in (
        ("revenue", 73_620e6, 55_179e6),
        ("cash", 13_212e6, 13_188e6),
    ):
        figure = cell(statements, metric, "FY2020")
        assert figure.value == printed_a_year_later
        assert figure.parts[0].fact.filing.accession == IBM.accession
        assert figure.restated_from is not None
        assert figure.restated_from.value == first_printed
        assert figure.restated_from.filing.accession == "0001558370-21-001489"

    net_income = cell(statements, "net_income", "FY2020")
    assert (net_income.value, net_income.restated_from) == (5_590e6, None)


@pytest.mark.parametrize("report", REPORTS, ids=lambda report: report.ticker)
def test_checks_find_nothing_wrong_with_correct_figures(report: Report) -> None:
    _, history = read(report.ticker)
    for statements in (annual_statements(history), quarterly_statements(history)):
        assert check_statements(statements, history) == statements
