"""Plausibility checks: problems are pointed out, and figures are never changed."""

from __future__ import annotations

from datetime import date

from app.financials.checks import check_statements, describe_record
from app.financials.facts import CompanyFacts, read_company_facts
from app.financials.periods import PERIOD_TAGS, History, build_history
from app.financials.picks import Note
from app.financials.rules import RULE_TAGS
from app.financials.statements import Statements, annual_statements, quarterly_statements
from tests.builders import ReportBuilder, annual, document, quarterly

CAPEX = "PaymentsToAcquirePropertyPlantAndEquipment"
OTHER_CAPEX = "PaymentsToAcquireOtherProductiveAssets"


def read(*reports: ReportBuilder) -> tuple[CompanyFacts, History]:
    company = read_company_facts([("0000000001", document(*reports))], RULE_TAGS | PERIOD_TAGS)
    return company, build_history(company)


def checked(*reports: ReportBuilder, quarters: bool = False) -> tuple[Statements, Statements]:
    """The statements before and after the checks."""
    _, history = read(*reports)
    statements = quarterly_statements(history) if quarters else annual_statements(history)
    return statements, check_statements(statements, history)


def new_notes(*reports: ReportBuilder, quarters: bool = False) -> dict[str, list[str]]:
    """What the checks added: {"revenue FY2025": ["caution: ..."]}."""
    before, after = checked(*reports, quarters=quarters)
    result = {}
    for metric_id, row in after.rows.items():
        for old, new in zip(before.rows[metric_id], row, strict=True):
            assert old.value == new.value
            added: tuple[Note, ...] = new.notes[len(old.notes) :]
            if added:
                key = f"{metric_id} {new.period.label}"
                result[key] = [f"{note.level}: {note.text}" for note in added]
    return result


def year(number: int, **amounts: float) -> ReportBuilder:
    report = annual(f"{number}-12-31", start=f"{number}-01-01")
    return report.flows(**{"Revenues": 100, "NetIncomeLoss": 10, **amounts})


def test_ordinary_figures_get_no_notes() -> None:
    reports = [year(number, OperatingIncomeLoss=15, **{CAPEX: 6}) for number in (2023, 2024, 2025)]
    assert new_notes(*reports) == {}


def test_negative_amounts_that_should_be_positive() -> None:
    notes = new_notes(year(2025, Revenues=-5, **{CAPEX: -3}))
    assert set(notes) == {"revenue FY2025", "capital_expenditures FY2025"}


def test_equity_above_total_assets() -> None:
    fine = year(2024).balances(Assets=100, StockholdersEquity=100)
    wrong = year(2025).balances(Assets=100, StockholdersEquity=140)
    notes = new_notes(fine, wrong)
    assert set(notes) == {"shareholders_equity FY2025", "total_equity FY2025"}
    assert "total assets" in notes["total_equity FY2025"][0]


def test_a_loss_is_not_suspicious() -> None:
    assert new_notes(year(2025, NetIncomeLoss=-40, OperatingIncomeLoss=-30)) == {}


def test_operating_income_above_revenue() -> None:
    assert set(new_notes(year(2025, OperatingIncomeLoss=130))) == {"operating_income FY2025"}


def test_a_count_in_the_wrong_scale() -> None:
    """Insperity 2012: 25.7 billion shares between two years with about 25 million."""
    tag = "EntityCommonStockSharesOutstanding"
    counts = {2023: 25_000_000, 2024: 25_700_000_000, 2025: 25_500_000}
    notes = new_notes(*(year(number).shares(**{tag: count}) for number, count in counts.items()))
    assert list(notes) == ["shares_outstanding FY2024"]
    assert "above" in notes["shares_outstanding FY2024"][0]


def test_a_jump_in_the_share_count_is_explained() -> None:
    reports = [
        year(number).shares(CommonStockSharesOutstanding=count)
        for number, count in ((2024, 100), (2025, 400))
    ]
    (note,) = new_notes(*reports)["shares_outstanding FY2025"]
    assert note.startswith("info")
    assert "split" in note


def test_a_big_change_together_with_a_different_tag() -> None:
    notes = new_notes(year(2024, **{CAPEX: 50}), year(2025, **{OTHER_CAPEX: 1}))
    assert list(notes) == ["capital_expenditures FY2025"]


def test_a_tag_that_was_only_renamed_is_harmless() -> None:
    """NVIDIA 2022: revenue grew by 61% and got a new tag, but the new report confirms the old
    figure for the year before."""
    contract = "RevenueFromContractWithCustomerExcludingAssessedTax"
    newer = annual("2025-12-31", start="2025-01-01").flows(NetIncomeLoss=10, **{contract: 180})
    newer.flows(start="2024-01-01", end="2024-12-31", NetIncomeLoss=10, **{contract: 100})
    assert new_notes(year(2024), newer) == {}


def quarters_of_2025(first_quarter_revenue: float) -> list[ReportBuilder]:
    ends = {1: "2025-03-31", 2: "2025-06-30", 3: "2025-09-30"}
    starts = {1: "2025-01-01", 2: "2025-04-01", 3: "2025-07-01"}
    reports = []
    for number, end in ends.items():
        revenue = first_quarter_revenue if number == 1 else 25
        report = quarterly(end, starts[number]).flows(Revenues=revenue, NetIncomeLoss=2)
        if number > 1:
            report.flows(start="2025-01-01", Revenues=25 * number, NetIncomeLoss=2 * number)
        reports.append(report)
    return [*reports, year(2025)]


class TestDebtAgainstInterest:
    """Ford's 2019 report tags $0.6B of debt for the whole company and $5.4B of interest."""

    def test_interest_that_the_debt_cannot_explain(self) -> None:
        report = year(2025, InterestExpense=54).balances(Assets=2_000, LongTermDebt=6)
        notes = new_notes(report)
        assert set(notes) == {"debt FY2025"}
        assert notes["debt FY2025"][0].startswith("caution: Interest expense")

    def test_usual_interest(self) -> None:
        report = year(2025, InterestExpense=4).balances(Assets=2_000, LongTermDebt=80)
        assert new_notes(report) == {}

    def test_debt_repaid_during_the_year(self) -> None:
        earlier = year(2024, InterestExpense=4).balances(Assets=2_000, LongTermDebt=80)
        repaid = year(2025, InterestExpense=3, RepaymentsOfDebt=80).balances(
            Assets=2_000, LongTermDebt=0
        )
        assert new_notes(earlier, repaid) == {}

    def test_interest_too_small_to_matter(self) -> None:
        """NVIDIA 2013: no debt, and $3M of interest on leases at a revenue of $4.3B."""
        report = year(2025, Revenues=4_280, InterestExpense=3)
        assert new_notes(report.balances(Assets=6_412, LongTermDebt=0)) == {}

    def test_debt_that_disappears_without_a_repayment(self) -> None:
        """Ford 2018: $154B of debt became $0.6B, because the company changed its tags."""
        before = year(2024, Revenues=156_776).balances(Assets=1, LongTermDebt=154_287)
        after = year(2025, Revenues=160_338).balances(Assets=1, LongTermDebtNoncurrent=600)
        notes = new_notes(before, after)
        assert list(notes) == ["debt FY2025"]
        assert "no repayment of that size" in notes["debt FY2025"][0]

    def test_debt_that_was_repaid(self) -> None:
        """Meta 2013."""
        before = year(2024, Revenues=5_089).balances(Assets=1, LongTermDebt=1_500)
        after = year(2025, Revenues=7_872, RepaymentsOfDebt=1_500)
        assert new_notes(before, after.balances(Assets=1, LongTermDebt=0)) == {}

    def test_banks_also_pay_interest_on_deposits(self) -> None:
        report = year(2025, InterestExpense=54, NoninterestIncome=20)
        assert new_notes(report.balances(Assets=2_000, LongTermDebt=6)) == {}

    def test_fourth_quarter_shows_the_same_balance_and_note(self) -> None:
        reports = [
            quarterly("2025-09-30", "2025-07-01").balances(Assets=2_000, LongTermDebt=6),
            year(2025, InterestExpense=54).balances(Assets=2_000, LongTermDebt=6),
        ]
        reports[0].flows(start="2025-01-01", Revenues=70, NetIncomeLoss=7)
        assert set(new_notes(*reports, quarters=True)) == {"debt Q4 FY2025"}


def test_quarters_that_add_up_are_fine() -> None:
    assert new_notes(*quarters_of_2025(25), quarters=True) == {}


def test_quarters_that_do_not_add_up_to_the_year() -> None:
    notes = new_notes(*quarters_of_2025(12), quarters=True)
    assert list(notes) == ["revenue Q4 FY2025"]
    assert notes["revenue Q4 FY2025"][0].startswith("caution")


class TestRecord:
    TODAY = date(2026, 6, 1)

    def describe(self, *reports: ReportBuilder, today: date = TODAY) -> list[str]:
        company, history = read(*reports)
        notes = describe_record(company, history, since=date(2000, 1, 1), today=today)
        return [f"{note.level}: {note.text}" for note in notes]

    def test_nothing_to_say(self) -> None:
        assert self.describe(year(2024), year(2025)) == []

    def test_old_data(self) -> None:
        (note,) = self.describe(year(2025), today=date(2028, 1, 1))
        assert note.startswith("caution: The latest report covers the period to December 31, 2025")

    def test_missing_years(self) -> None:
        (note,) = self.describe(year(2022), year(2025))
        assert note.startswith("caution: The SEC's data has no annual report")

    def test_gaps_before_the_first_period_shown_are_not_mentioned(self) -> None:
        company, history = read(year(2015), year(2024), year(2025))
        since = date(2024, 1, 1)
        assert describe_record(company, history, since=since, today=self.TODAY) == ()

    def test_changed_year_end(self) -> None:
        march = annual("2024-03-31", start="2023-04-01").flows(Revenues=1, NetIncomeLoss=1)
        (note,) = self.describe(march, year(2025))
        assert note.startswith("info: The fiscal year-end changed")

    def test_unusable_entries(self) -> None:
        broken = annual("2025-12-31", filed="2025-01-31").flows(Revenues=1)
        (note,) = self.describe(year(2025), broken)
        assert note == "info: 1 entry was left out because of an impossible date or value."

    def test_switch_to_ifrs(self) -> None:
        """Toyota's US-GAAP figures end in March 2020."""
        body = document(annual("2025-12-31", form="20-F").flows(Revenues=1, NetIncomeLoss=1))
        later = {"end": "2026-12-31", "val": 5, "form": "20-F", "filed": "2027-03-01", "accn": "x"}
        body["facts"]["ifrs-full"] = {"Assets": {"units": {"JPY": [later]}}}
        company = read_company_facts([("0000000001", body)], RULE_TAGS | PERIOD_TAGS)
        history = build_history(company)
        (note,) = describe_record(company, history, since=date(2000, 1, 1), today=date(2027, 4, 1))
        assert (note.level, "IFRS" in note.text) == ("caution", True)

    def test_two_filers(self) -> None:
        new = document(annual("2026-12-31").flows(Revenues=2, NetIncomeLoss=1))
        old = document(annual("2025-12-31").flows(Revenues=1, NetIncomeLoss=1))
        company = read_company_facts(
            [("0000000002", new), ("0000000001", old)], RULE_TAGS | PERIOD_TAGS
        )
        (note,) = describe_record(
            company, build_history(company), since=date(2000, 1, 1), today=date(2027, 4, 1)
        )
        assert "new holding company" in note.text
