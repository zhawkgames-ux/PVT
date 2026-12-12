"""The financials service: choosing the source, caching, and explaining what is missing."""

from __future__ import annotations

from collections.abc import Callable

import pytest

from app.providers.base import CompanyRecord, ProviderDataError, ProviderUnavailableError
from app.services.company_directory import CompanyDirectoryService
from app.services.company_financials import CompanyFinancials, CompanyFinancialsService
from tests.builders import annual, document, quarterly
from tests.fakes import FakeClock, FakeDirectoryProvider, FakeFundamentalsProvider

COKE = "0000021344"  # CIK of ticker KO in the sample directory


def report(number: int = 2025, revenue: float = 100):
    return annual(f"{number}-12-31", start=f"{number}-01-01", filed="2026-01-10").flows(
        Revenues=revenue, NetIncomeLoss=10
    )


@pytest.fixture
def service(
    make_service: Callable[..., CompanyDirectoryService],
    make_financials: Callable[..., CompanyFinancialsService],
    sample_records: list[CompanyRecord],
) -> Callable[[FakeFundamentalsProvider], CompanyFinancialsService]:
    directory = make_service(provider=FakeDirectoryProvider(sample_records))
    return lambda fundamentals: make_financials(directory, fundamentals)


def get(
    service: CompanyFinancialsService, ticker: str = "KO", frequency="annual", limit: int = 10
) -> CompanyFinancials:
    financials, _ = service.get(ticker, frequency, limit)
    assert financials is not None
    return financials


def test_figures_of_a_real_company_come_from_the_sec(service) -> None:
    fundamentals = FakeFundamentalsProvider({COKE: document(report())})
    result = get(service(fundamentals))

    assert result.status == "available"
    assert result.message is None
    assert result.statements is not None
    assert result.statements.rows["revenue"][0].value == 100
    assert result.currency == "USD"
    assert result.source.provider.id == "sec_edgar"
    assert result.source.dataset_url == f"https://data.sec.gov/api/xbrl/companyfacts/CIK{COKE}.json"
    assert not result.source.is_stale


def test_the_second_request_uses_the_stored_copy(service, clock: FakeClock) -> None:
    fundamentals = FakeFundamentalsProvider({COKE: document(report())})
    financials = service(fundamentals)
    get(financials)
    get(financials, frequency="quarterly")
    assert fundamentals.calls == [COKE]

    clock.advance(hours=25)
    fundamentals.documents[COKE] = document(report(revenue=120))
    refreshed = get(financials)
    assert fundamentals.calls == [COKE, COKE]
    assert refreshed.statements is not None
    assert refreshed.statements.rows["revenue"][0].value == 120


def test_an_outage_keeps_the_stored_copy_and_says_so(service, clock: FakeClock) -> None:
    fundamentals = FakeFundamentalsProvider({COKE: document(report())})
    financials = service(fundamentals)
    get(financials)
    clock.advance(hours=25)
    fundamentals.error = ProviderUnavailableError("Could not reach the SEC.")

    result = get(financials)
    assert result.statements is not None
    assert result.source.is_stale
    assert "2026-01-15 12:00 UTC" in (result.source.notice or "")
    assert "Could not reach the SEC." in (result.source.notice or "")


def test_an_outage_without_a_stored_copy_is_an_error_and_never_mock_data(service) -> None:
    fundamentals = FakeFundamentalsProvider(error=ProviderUnavailableError("Could not reach it."))
    with pytest.raises(ProviderUnavailableError):
        get(service(fundamentals))


def test_unreadable_data_is_an_error(service) -> None:
    fundamentals = FakeFundamentalsProvider({COKE: {"cik": 21344, "no": "facts"}})
    with pytest.raises(ProviderDataError):
        get(service(fundamentals))


def test_unknown_ticker(service) -> None:
    financials, directory_report = service(FakeFundamentalsProvider()).get("NOPE", "annual", 10)
    assert financials is None
    assert directory_report.provider.id == "sec_edgar"


def test_a_company_without_financial_data(service) -> None:
    result = get(service(FakeFundamentalsProvider()))
    assert (result.status, result.statements) == ("no_data", None)
    assert result.message


def test_a_company_that_reports_under_ifrs(service) -> None:
    body = document()
    entry = {"end": "2025-12-31", "val": 5, "form": "20-F", "filed": "2026-01-10", "accn": "x"}
    body["facts"]["ifrs-full"] = {"Assets": {"units": {"EUR": [entry]}}}
    result = get(service(FakeFundamentalsProvider({COKE: body})))
    assert result.status == "ifrs_only"
    assert "IFRS" in (result.message or "")


def test_a_company_without_quarterly_reports(service) -> None:
    fundamentals = FakeFundamentalsProvider({COKE: document(report())})
    result = get(service(fundamentals), frequency="quarterly")
    assert result.status == "no_reports"
    assert "no quarterly reports" in (result.message or "")


def test_a_company_without_any_complete_report(service) -> None:
    too_short = annual("2025-12-31", start="2025-12-01").flows(Revenues=1, NetIncomeLoss=1)
    result = get(service(FakeFundamentalsProvider({COKE: document(too_short)})))
    assert result.status == "no_reports"


def test_only_the_latest_periods_are_returned_but_growth_still_knows_the_year_before(
    service,
) -> None:
    reports = [report(year, revenue) for year, revenue in ((2023, 80), (2024, 100), (2025, 110))]
    result = get(service(FakeFundamentalsProvider({COKE: document(*reports)})), limit=2)
    assert result.statements is not None
    assert result.ratios is not None
    assert [period.label for period in result.statements.periods] == ["FY2024", "FY2025"]
    assert result.total_periods == 3
    growth = [cell.value for cell in result.ratios["revenue_growth"]]
    assert growth == [pytest.approx(0.25), pytest.approx(0.10)]


def test_history_from_before_a_reorganization_is_included(service) -> None:
    old = "0000000099"
    fundamentals = FakeFundamentalsProvider(
        {COKE: document(report(2025)), old: document(report(2024))}
    )
    fundamentals.predecessors[COKE] = old
    result = get(service(fundamentals))
    assert result.statements is not None
    assert [period.label for period in result.statements.periods] == ["FY2024", "FY2025"]
    assert fundamentals.calls == [COKE, old]


class TestMockCompanies:
    @pytest.fixture
    def demo(
        self,
        make_service: Callable[..., CompanyDirectoryService],
        make_financials: Callable[..., CompanyFinancialsService],
    ) -> CompanyFinancialsService:
        return make_financials(make_service(mode="mock"))

    @pytest.mark.parametrize("ticker", [f"DEMO{number}" for number in range(1, 7)])
    @pytest.mark.parametrize("frequency", ["annual", "quarterly"])
    def test_every_demo_company_has_figures_marked_as_mock(
        self, demo: CompanyFinancialsService, ticker: str, frequency: str
    ) -> None:
        result = get(demo, ticker, frequency)
        assert result.status == "available"
        assert result.source.provider.is_mock
        assert result.statements is not None
        assert result.statements.rows["net_income"][-1].value is not None

    def test_they_show_the_special_cases(self, demo: CompanyFinancialsService) -> None:
        def latest(ticker: str, metric_id: str) -> float | None:
            statements = get(demo, ticker).statements
            assert statements is not None
            return statements.rows[metric_id][-1].value

        assert latest("DEMO4", "operating_income") is None  # a bank
        assert latest("DEMO6", "revenue") is None  # nothing sold yet
        assert latest("DEMO6", "net_income") == -140_000_000

    def test_quarters_add_up(self, demo: CompanyFinancialsService) -> None:
        years, quarters = get(demo, "DEMO2"), get(demo, "DEMO2", "quarterly")
        assert years.statements is not None
        assert quarters.statements is not None
        last_four = quarters.statements.rows["revenue"][-4:]
        assert sum(cell.value or 0 for cell in last_four) == (
            years.statements.rows["revenue"][-1].value
        )


def test_a_quarterly_request_for_a_company_with_quarters(service) -> None:
    first = quarterly("2025-03-31", "2025-01-01").flows(Revenues=20, NetIncomeLoss=1)
    result = get(service(FakeFundamentalsProvider({COKE: document(first)})), frequency="quarterly")
    assert result.statements is not None
    assert [period.label for period in result.statements.periods] == ["Q1 FY2025"]
