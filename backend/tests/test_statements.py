"""Statements: which report a figure comes from, and how quarters are calculated."""

from __future__ import annotations

import pytest

from app.financials.facts import read_company_facts
from app.financials.periods import PERIOD_TAGS, build_history
from app.financials.rules import RULE_TAGS
from app.financials.statements import (
    Cell,
    Statements,
    annual_statements,
    quarterly_statements,
)
from tests.builders import ReportBuilder, annual, document, quarterly

CASH_FLOW = "NetCashProvidedByUsedInOperatingActivities"
CAPEX = "PaymentsToAcquirePropertyPlantAndEquipment"


def history(*reports: ReportBuilder):
    documents = [("0000000001", document(*reports))]
    return build_history(read_company_facts(documents, RULE_TAGS | PERIOD_TAGS))


def yearly(*reports: ReportBuilder) -> Statements:
    return annual_statements(history(*reports))


def by_quarter(*reports: ReportBuilder) -> Statements:
    return quarterly_statements(history(*reports))


def cell(statements: Statements, metric_id: str, label: str) -> Cell:
    labels = [period.label for period in statements.periods]
    return statements.rows[metric_id][labels.index(label)]


def year(number: int, **amounts: float) -> ReportBuilder:
    """An annual report with a given revenue and whatever else the test needs."""
    amounts = {"Revenues": 100, "NetIncomeLoss": 10, **amounts}
    return annual(f"{number}-12-31", start=f"{number}-01-01").flows(**amounts)


def quarter(number: int, *, to_date: dict[str, float], **three_months: float) -> ReportBuilder:
    """A 2025 quarterly report with its three-month and year-to-date columns."""
    start, end = {
        1: ("2025-01-01", "2025-03-31"),
        2: ("2025-04-01", "2025-06-30"),
        3: ("2025-07-01", "2025-09-30"),
    }[number]
    report = quarterly(end, start).flows(**three_months)
    return report.flows(start="2025-01-01", **to_date)


def all_of_2025(**fourth: float) -> list[ReportBuilder]:
    """Three quarterly reports and the annual one. Cash flow only comes as year-to-date."""
    return [
        quarter(1, Revenues=20, NetIncomeLoss=2, to_date={CASH_FLOW: 5, CAPEX: 1}),
        quarter(
            2,
            Revenues=25,
            NetIncomeLoss=3,
            to_date={"Revenues": 45, "NetIncomeLoss": 5, CASH_FLOW: 12, CAPEX: 3},
        ),
        quarter(
            3,
            Revenues=30,
            NetIncomeLoss=4,
            to_date={"Revenues": 75, "NetIncomeLoss": 9, CASH_FLOW: 21, CAPEX: 6},
        ),
        year(2025, **{"Revenues": 110, "NetIncomeLoss": 14, CASH_FLOW: 33, CAPEX: 10, **fourth}),
    ]


class TestYears:
    def test_every_metric_has_one_cell_per_year(self) -> None:
        result = yearly(year(2024), year(2025))
        assert [period.label for period in result.periods] == ["FY2024", "FY2025"]
        assert all(len(row) == 2 for row in result.rows.values())

    def test_a_missing_figure_stays_missing(self) -> None:
        missing = cell(yearly(year(2025)), "operating_income", "FY2025")
        assert missing.value is None
        assert missing.missing_reason

    def test_each_year_cites_its_own_report(self) -> None:
        later = year(2025).flows(start="2024-01-01", end="2024-12-31", Revenues=100)
        figure = cell(yearly(year(2024), later), "revenue", "FY2024")
        assert figure.parts[0].fact.filing.accession.startswith("10-K-2024")
        assert figure.restated_from is None

    def test_a_restated_year_uses_the_newest_version_and_keeps_the_original(self) -> None:
        later = year(2025).flows(
            start="2024-01-01", end="2024-12-31", Revenues=90, NetIncomeLoss=10
        )
        result = yearly(year(2024), later)

        revenue = cell(result, "revenue", "FY2024")
        assert revenue.value == 90
        assert revenue.parts[0].fact.filing.accession.startswith("10-K-2025")
        assert revenue.restated_from is not None
        assert revenue.restated_from.value == 100
        assert revenue.restated_from.filing.accession.startswith("10-K-2024")
        assert cell(result, "net_income", "FY2024").restated_from is None

    def test_a_small_correction_counts_too(self) -> None:
        """IBM's cash for 2020 went from 13,212 to 13,188 after it spun off Kyndryl."""
        tag = "CashAndCashEquivalentsAtCarryingValue"
        original = year(2024).balances(Assets=156_000_000_000, **{tag: 13_212_000_000})
        later = year(2025).balances(
            end="2024-12-31", Assets=155_971_000_000, **{tag: 13_188_000_000}
        )
        figure = cell(yearly(original, later), "cash", "FY2024")
        assert figure.value == 13_188_000_000
        assert figure.restated_from is not None
        assert figure.restated_from.value == 13_212_000_000

    @pytest.mark.parametrize("repeated", [391_000_000_000, 391_040_000_000, 391_035_000_000])
    def test_rounding_is_not_a_correction(self, repeated: int) -> None:
        """Later reports also repeat a figure in their notes, as "$391.0 billion"."""
        later = year(2025).flows(
            start="2024-01-01", end="2024-12-31", Revenues=repeated, NetIncomeLoss=10
        )
        figure = cell(yearly(year(2024, Revenues=391_035_000_000), later), "revenue", "FY2024")
        assert (figure.value, figure.restated_from) == (391_035_000_000, None)

    def test_a_small_correction_never_brings_in_other_lines(self) -> None:
        """Chatham Lodging: the later report has no total, only lines that overlap."""
        original = year(2024).balances(Assets=1_000_000, LongTermDebt=486_109, LoansPayable=394_544)
        later = year(2025).balances(
            end="2024-12-31", Assets=1_000_000, LoansPayable=394_410, SecuredDebt=484_135
        )
        figure = cell(yearly(original, later), "debt", "FY2024")
        assert (figure.value, figure.restated_from) == (486_109, None)

    def test_a_renamed_line_is_not_a_restatement(self) -> None:
        contract = "RevenueFromContractWithCustomerExcludingAssessedTax"
        later = annual("2025-12-31", start="2025-01-01").flows(NetIncomeLoss=10, **{contract: 120})
        later.flows(start="2024-01-01", end="2024-12-31", NetIncomeLoss=10, **{contract: 100})
        figure = cell(yearly(year(2024), later), "revenue", "FY2024")
        assert (figure.value, figure.restated_from) == (100, None)
        assert figure.parts[0].fact.tag == "Revenues"

    def test_figure_missing_from_a_restated_year_gets_a_caution(self) -> None:
        """The newer report restates revenue but no longer shows capital spending."""
        later = year(2025).flows(
            start="2024-01-01", end="2024-12-31", Revenues=90, NetIncomeLoss=10
        )
        figure = cell(yearly(year(2024, **{CAPEX: 7}), later), "capital_expenditures", "FY2024")
        assert figure.value == 7
        assert [note.level for note in figure.notes] == ["caution"]

    def test_a_later_report_can_complete_a_doubtful_figure(self) -> None:
        """Broadcom tagged its 2024 amortization only in the 2025 report."""
        original = year(2024, Depreciation=5).balances(FiniteLivedIntangibleAssetsNet=400)
        later = year(2025).flows(
            start="2024-01-01",
            end="2024-12-31",
            Revenues=100,
            NetIncomeLoss=10,
            Depreciation=5,
            AmortizationOfIntangibleAssets=90,
        )
        figure = cell(yearly(original, later), "depreciation_and_amortization", "FY2024")
        assert (figure.value, figure.notes, figure.restated_from) == (95, (), None)

    def test_balances_are_read_at_the_end_of_the_year(self) -> None:
        tag = "CashAndCashEquivalentsAtCarryingValue"
        report = year(2025).balances(Assets=500, **{tag: 30})
        report.balances(end="2024-12-31", Assets=400, **{tag: 20})
        assert cell(yearly(report), "cash", "FY2025").value == 30

    def test_share_counts_are_not_adjusted_for_later_splits(self) -> None:
        earlier = year(2024).shares(CommonStockSharesOutstanding=10)
        later = year(2025).shares(CommonStockSharesOutstanding=40)
        later.shares(end="2024-12-31", CommonStockSharesOutstanding=40)
        result = yearly(earlier, later)
        assert cell(result, "shares_outstanding", "FY2024").value == 10
        assert cell(result, "shares_outstanding", "FY2025").value == 40

    def test_an_amended_report_replaces_the_original(self) -> None:
        original = year(2025)
        amended = annual("2025-12-31", form="10-K/A", start="2025-01-01", filed="2026-06-30")
        amended.flows(Revenues=95, NetIncomeLoss=10)
        figure = cell(yearly(original, amended), "revenue", "FY2025")
        assert figure.value == 95
        assert figure.restated_from is not None
        assert figure.restated_from.value == 100


class TestQuarters:
    def test_income_is_read_from_the_three_month_column(self) -> None:
        figure = cell(by_quarter(*all_of_2025()), "revenue", "Q2 FY2025")
        assert (figure.value, figure.formula) == (25, None)

    def test_cash_flow_is_the_difference_between_two_reports(self) -> None:
        result = by_quarter(*all_of_2025())
        assert [cell.value for cell in result.rows["operating_cash_flow"]] == [5, 7, 9, 12]
        assert [cell.value for cell in result.rows["capital_expenditures"]] == [1, 2, 3, 4]
        figure = cell(result, "operating_cash_flow", "Q3 FY2025")
        assert figure.formula == "First nine months minus first six months"
        assert [(part.sign, part.fact.value) for part in figure.parts] == [(1, 21), (-1, 12)]

    def test_the_fourth_quarter_is_the_year_minus_nine_months(self) -> None:
        figure = cell(by_quarter(*all_of_2025()), "revenue", "Q4 FY2025")
        assert figure.value == 35
        assert figure.formula == "Full year minus first nine months"

    def test_quarters_add_up_to_the_year(self) -> None:
        reports = all_of_2025()
        quarters, years = by_quarter(*reports), yearly(*reports)
        for metric_id in ("revenue", "net_income", "operating_cash_flow", "capital_expenditures"):
            total = sum(cell.value or 0 for cell in quarters.rows[metric_id])
            assert total == years.rows[metric_id][-1].value

    def test_fourth_quarter_balances_come_from_the_annual_report(self) -> None:
        *quarters, full_year = all_of_2025()
        full_year.balances(Assets=500, CashAndCashEquivalentsAtCarryingValue=30)
        assert cell(by_quarter(*quarters, full_year), "cash", "Q4 FY2025").value == 30

    def test_revenue_survives_a_renamed_tag(self) -> None:
        """NVIDIA's 2020 annual report names revenue differently than its quarterly reports."""
        reports = all_of_2025()[:3]
        contract = "RevenueFromContractWithCustomerExcludingAssessedTax"
        renamed = annual("2025-12-31", start="2025-01-01").flows(
            NetIncomeLoss=14, **{contract: 110}
        )
        assert cell(by_quarter(*reports, renamed), "revenue", "Q4 FY2025").value == 35

    def test_a_renamed_tag_with_a_different_meaning_is_rejected(self) -> None:
        """The rest of the year would be ten times an average quarter."""
        reports = all_of_2025()[:3]
        contract = "RevenueFromContractWithCustomerExcludingAssessedTax"
        other = annual("2025-12-31", start="2025-01-01").flows(NetIncomeLoss=14, **{contract: 325})
        figure = cell(by_quarter(*reports, other), "revenue", "Q4 FY2025")
        assert figure.value is None
        assert "different tags" in (figure.missing_reason or "")

    def test_an_impossible_difference_is_rejected(self) -> None:
        """DuPont: the year leaves out a division that the nine months still contain."""
        figure = cell(by_quarter(*all_of_2025(Revenues=60)), "revenue", "Q4 FY2025")
        assert figure.value is None
        assert "don't fit together" in (figure.missing_reason or "")

    def test_a_loss_is_a_possible_difference(self) -> None:
        assert (
            cell(by_quarter(*all_of_2025(NetIncomeLoss=1)), "net_income", "Q4 FY2025").value == -8
        )

    def test_a_restated_nine_month_figure_changes_the_fourth_quarter(self) -> None:
        """Conagra's original nine months, 1,361, look like the full year of 1,365."""
        tag = "OperatingIncomeLoss"
        reports = [
            quarter(1, to_date={"Revenues": 20, tag: 494}),
            quarter(2, to_date={"Revenues": 45, tag: 966}),
            quarter(3, to_date={"Revenues": 75, tag: 1_361}),
            year(2025, **{tag: 1_365}),
            quarterly("2026-09-30", "2026-07-01").flows(
                start="2025-01-01", end="2025-09-30", Revenues=75, **{tag: 1_044}
            ),
            year(2026, **{tag: 1_400}).flows(
                start="2025-01-01", end="2025-12-31", Revenues=110, NetIncomeLoss=14, **{tag: 1_365}
            ),
        ]
        figure = cell(by_quarter(*reports), "operating_income", "Q4 FY2025")
        assert figure.value == 321
        assert figure.restated_from is not None
        assert figure.restated_from.value == 4

    def test_next_years_report_can_restate_a_quarter(self) -> None:
        next_year = quarterly("2026-03-31", "2026-01-01").flows(Revenues=24, NetIncomeLoss=2)
        next_year.flows(start="2025-01-01", end="2025-03-31", Revenues=18, NetIncomeLoss=2)
        figure = cell(by_quarter(*all_of_2025(), next_year), "revenue", "Q1 FY2025")
        assert figure.value == 18
        assert figure.restated_from is not None
        assert figure.restated_from.value == 20
