"""Reading the SEC's file: which numbers are trusted, and which are left out."""

from __future__ import annotations

from datetime import date

import pytest

from app.financials.facts import FactsFormatError, read_company_facts
from tests.builders import annual, document, quarterly

TAGS = {"Revenues", "Assets", "CommonStockSharesOutstanding", "EntityCommonStockSharesOutstanding"}


def read(*reports, tags=TAGS):
    return read_company_facts([("0000000001", document(*reports))], tags)


def test_a_fact_keeps_its_value_dates_and_filing() -> None:
    report = annual("2025-12-31", filed="2026-02-10", accession="0000000001-26-000007")
    company = read(report.flows(Revenues=1234))

    (fact,) = company.facts
    assert (fact.tag, fact.value) == ("Revenues", 1234)
    assert (fact.start, fact.end, fact.days) == (date(2025, 1, 1), date(2025, 12, 31), 365)
    assert fact.filing.accession == "0000000001-26-000007"
    assert (fact.filing.form, fact.filing.filed) == ("10-K", date(2026, 2, 10))
    assert fact.filing.filer_id == "0000000001"
    assert company.entity_name == "Test Corp"


def test_a_balance_has_no_start_date() -> None:
    (fact,) = read(annual("2025-12-31").balances(Assets=10)).facts
    assert fact.start is None
    assert fact.days is None


def test_only_annual_and_quarterly_reports_count() -> None:
    """A merger document can hold another company's numbers, so it's never read."""
    company = read(
        annual("2025-12-31").flows(Revenues=100),
        annual("2025-12-31", form="S-4").flows(Revenues=999),
        annual("2025-12-31", form="8-K").flows(Revenues=998),
        annual("2025-12-31", form="DEF 14A").flows(Revenues=997),
    )
    assert [fact.value for fact in company.facts] == [100]
    assert company.skipped == 0  # left out on purpose, so not counted as unusable


def test_tags_we_do_not_map_are_ignored() -> None:
    company = read(annual("2025-12-31").flows(Revenues=100, SomethingElse=5))
    assert [fact.tag for fact in company.facts] == ["Revenues"]


def test_impossible_entries_are_skipped_and_counted() -> None:
    good = annual("2025-12-31").flows(Revenues=100)
    from_the_future = annual("2025-12-31", filed="2025-06-30").flows(Revenues=1)
    ends_before_it_starts = annual("2025-12-31", start="2026-01-05").flows(Revenues=2)
    no_number = annual("2025-12-31").flows(Revenues="n/a")
    bad_date = annual("2025-12-31").flows(end="2025-13-45", Revenues=3)

    company = read(good, from_the_future, ends_before_it_starts, no_number, bad_date)
    assert [fact.value for fact in company.facts] == [100]
    assert company.skipped == 4


def test_only_the_reporting_currency_is_kept() -> None:
    """Alibaba reports in yuan and adds US dollar amounts for convenience."""
    yuan = annual("2025-12-31", form="20-F", currency="CNY", accession="same-report")
    dollars = annual("2025-12-31", form="20-F", currency="USD", accession="same-report")
    company = read(
        yuan.flows(Revenues=700).balances(Assets=900).shares(CommonStockSharesOutstanding=50),
        dollars.flows(Revenues=100),
    )
    assert company.currency == "CNY"
    assert {fact.tag: fact.value for fact in company.facts} == {
        "Revenues": 700,
        "Assets": 900,
        "CommonStockSharesOutstanding": 50,  # a count has no currency
    }


def test_currency_follows_the_latest_annual_report() -> None:
    company = read(
        annual("2023-12-31", currency="USD").flows(Revenues=1).balances(Assets=2),
        annual("2024-12-31", currency="EUR").flows(Revenues=3),
        quarterly("2025-03-31", "2025-01-01", currency="USD").flows(Revenues=4),
    )
    assert company.currency == "EUR"


def test_two_filers_are_combined_and_stay_distinguishable() -> None:
    """Exxon Mobil's history continues under a new holding company."""
    new = document(annual("2026-12-31").flows(Revenues=2), name="Holdings")
    old = document(annual("2025-12-31").flows(Revenues=1), name="Old Corp")
    company = read_company_facts([("0000000002", new), ("0000000001", old)], TAGS)
    assert company.entity_name == "Holdings"
    assert {fact.filing.filer_id: fact.value for fact in company.facts} == {
        "0000000002": 2,
        "0000000001": 1,
    }


def test_ifrs_figures_are_noticed_but_not_read() -> None:
    body = document()
    entry = {"end": "2025-12-31", "val": 5, "form": "20-F", "filed": "2026-03-01", "accn": "x"}
    body["facts"]["ifrs-full"] = {"Assets": {"units": {"EUR": [entry]}}}
    company = read_company_facts([("0000000001", body)], TAGS)
    assert company.facts == ()
    assert company.currency is None
    assert company.latest_ifrs_date == date(2025, 12, 31)


def test_a_document_without_facts_is_an_error() -> None:
    with pytest.raises(FactsFormatError):
        read_company_facts([("0000000001", {"cik": 1})], TAGS)
