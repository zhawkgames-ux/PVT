"""Fiscal years and quarters, worked out from dates."""

from __future__ import annotations

from app.financials.facts import read_company_facts
from app.financials.periods import PERIOD_TAGS, History, build_history
from tests.builders import ReportBuilder, annual, document, quarterly


def history(*reports: ReportBuilder) -> History:
    return build_history(read_company_facts([("0000000001", document(*reports))], PERIOD_TAGS))


def labels(periods) -> list[str]:
    return [f"{period.label} {period.start}..{period.end}" for period in periods]


def test_a_year_comes_from_its_annual_report() -> None:
    result = history(annual("2025-12-31").flows(Revenues=1, NetIncomeLoss=1))
    assert labels(result.years) == ["FY2025 2025-01-01..2025-12-31"]
    assert result.quarters == ()


def test_earlier_years_repeated_in_a_report_are_added() -> None:
    """The oldest electronic report also shows the two years before it."""
    result = history(
        annual("2025-12-31")
        .flows(Revenues=3, NetIncomeLoss=3)
        .flows(start="2024-01-01", end="2024-12-31", Revenues=2, NetIncomeLoss=2)
        .flows(start="2023-01-01", end="2023-12-31", Revenues=1, NetIncomeLoss=1)
    )
    assert [year.label for year in result.years] == ["FY2023", "FY2024", "FY2025"]


def test_year_names_follow_the_company() -> None:
    """Walmart calls the year to January 2026 fiscal 2026. Target calls it fiscal 2025."""
    walmart = history(annual("2026-01-31", fiscal_year=2026).flows(Revenues=1, NetIncomeLoss=1))
    target = history(annual("2026-01-31", fiscal_year=2025).flows(Revenues=1, NetIncomeLoss=1))
    assert walmart.years[0].label == "FY2026"
    assert target.years[0].label == "FY2025"


def test_one_mislabelled_filing_does_not_rename_the_years() -> None:
    result = history(
        annual("2023-12-31", fiscal_year=2023).flows(Revenues=1, NetIncomeLoss=1),
        annual("2024-12-31", fiscal_year=2025).flows(Revenues=1, NetIncomeLoss=1),
        annual("2025-12-31", fiscal_year=2025).flows(Revenues=1, NetIncomeLoss=1),
    )
    assert [year.label for year in result.years] == ["FY2023", "FY2024", "FY2025"]


def test_a_52_week_year_may_end_in_early_january() -> None:
    result = history(
        annual("2024-12-28", start="2023-12-31", fiscal_year=2024).flows(
            Revenues=1, NetIncomeLoss=1
        ),
        annual("2026-01-03", start="2024-12-29", fiscal_year=2025).flows(
            Revenues=1, NetIncomeLoss=1
        ),
    )
    assert [year.label for year in result.years] == ["FY2024", "FY2025"]


def test_quarters_and_the_added_fourth_quarter() -> None:
    first = quarterly("2025-03-31", "2025-01-01").flows(Revenues=1, NetIncomeLoss=1)
    second = (
        quarterly("2025-06-30", "2025-04-01")
        .flows(Revenues=1, NetIncomeLoss=1)
        .flows(start="2025-01-01", Revenues=2, NetIncomeLoss=2)
    )
    third = (
        quarterly("2025-09-30", "2025-07-01")
        .flows(Revenues=1, NetIncomeLoss=1)
        .flows(start="2025-01-01", Revenues=3, NetIncomeLoss=3)
    )
    unfinished = history(first, second, third)
    assert [quarter.label for quarter in unfinished.quarters] == [
        "Q1 FY2025",
        "Q2 FY2025",
        "Q3 FY2025",
    ]

    year = annual("2025-12-31").flows(Revenues=4, NetIncomeLoss=4)
    finished = history(first, second, third, year)
    assert labels(finished.quarters)[-1] == "Q4 FY2025 2025-10-01..2025-12-31"
    assert finished.quarter_before(finished.quarters[3]) == finished.quarters[2]
    assert finished.quarter_before(finished.quarters[0]) is None
    assert finished.year_of(finished.quarters[1]) == finished.years[0]


def test_quarters_of_unequal_length() -> None:
    """Costco's first three quarters have 12 weeks and the last one 16."""
    result = history(
        quarterly("2024-11-24", "2024-09-02").flows(Revenues=1, NetIncomeLoss=1),
        quarterly("2025-02-16", "2024-11-25")
        .flows(Revenues=1, NetIncomeLoss=1)
        .flows(start="2024-09-02", Revenues=2, NetIncomeLoss=2),
        quarterly("2025-05-11", "2025-02-17")
        .flows(Revenues=1, NetIncomeLoss=1)
        .flows(start="2024-09-02", Revenues=3, NetIncomeLoss=3),
        annual("2025-08-31", start="2024-09-02").flows(Revenues=4, NetIncomeLoss=4),
    )
    assert labels(result.quarters) == [
        "Q1 FY2025 2024-09-02..2024-11-24",
        "Q2 FY2025 2024-11-25..2025-02-16",
        "Q3 FY2025 2025-02-17..2025-05-11",
        "Q4 FY2025 2025-05-12..2025-08-31",
    ]


def test_change_of_year_end_keeps_period_keys_unique() -> None:
    result = history(
        annual("2024-06-30").flows(Revenues=1, NetIncomeLoss=1),
        annual("2025-12-31").flows(Revenues=2, NetIncomeLoss=2),
    )
    assert [year.key for year in result.years] == ["FY-2024-06-30", "FY-2025-12-31"]


def test_a_transition_report_alone_is_not_a_year() -> None:
    six_months = annual("2024-12-31", form="10-KT", start="2024-07-01")
    result = history(
        annual("2024-06-30").flows(Revenues=1, NetIncomeLoss=1),
        six_months.flows(Revenues=1, NetIncomeLoss=1),
    )
    assert [year.key for year in result.years] == ["FY-2024-06-30"]


def test_a_report_gives_values_for_any_period_it_shows() -> None:
    report = history(
        annual("2025-12-31")
        .flows(Revenues=20, NetIncomeLoss=2)
        .flows(start="2024-01-01", end="2024-12-31", Revenues=10, NetIncomeLoss=1)
        .balances(Assets=50)
        .balances(end="2024-12-31", Assets=40)
        .shares(end="2026-01-31", EntityCommonStockSharesOutstanding=7)
    ).annual_reports[0]
    this_year = report.values(report.period.start, report.period.end)
    last_year = report.values(
        report.period.start.replace(year=2024), report.period.end.replace(year=2024)
    )

    assert {tag: fact.value for tag, fact in this_year.items()} == {
        "Revenues": 20,
        "NetIncomeLoss": 2,
        "Assets": 50,
        "EntityCommonStockSharesOutstanding": 7,  # the cover page belongs to this year only
    }
    assert {tag: fact.value for tag, fact in last_year.items()} == {
        "Revenues": 10,
        "NetIncomeLoss": 1,
        "Assets": 40,
    }
