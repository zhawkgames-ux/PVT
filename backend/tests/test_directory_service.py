"""Caching, freshness and fallback rules of CompanyDirectoryService (docs/DECISIONS.md, D8)."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.db.models import CachedCompany
from app.providers.base import CompanyRecord, ProviderUnavailableError
from app.services.company_directory import CompanyDirectoryService
from app.services.company_search import rank_companies
from tests.fakes import FakeClock, FakeDirectoryProvider

MakeService = Callable[..., CompanyDirectoryService]
MakeProvider = Callable[..., FakeDirectoryProvider]


def cached_rows(session_factory: sessionmaker[Session]) -> int:
    with session_factory() as session:
        return session.scalar(select(func.count()).select_from(CachedCompany)) or 0


def test_first_request_downloads_and_caches(
    make_service: MakeService,
    make_provider: MakeProvider,
    sample_records: list[CompanyRecord],
    session_factory: sessionmaker[Session],
    clock: FakeClock,
) -> None:
    provider = make_provider(sample_records)
    matches, source = make_service(provider=provider).search("apple", limit=5)

    assert matches[0].record.ticker == "AAPL"
    assert (source.provider.id, source.provider.is_mock) == ("sec_edgar", False)
    assert source.retrieved_at == clock.now
    assert (source.is_stale, source.notice) == (False, None)
    assert provider.calls == 1
    assert cached_rows(session_factory) == len(sample_records)


def test_fresh_cache_is_reused(
    make_service: MakeService,
    make_provider: MakeProvider,
    sample_records: list[CompanyRecord],
    clock: FakeClock,
) -> None:
    provider = make_provider(sample_records)
    service = make_service(provider=provider)
    service.search("apple", limit=5)
    clock.advance(hours=23)
    service.search("microsoft", limit=5)
    assert provider.calls == 1


def test_stale_cache_is_refreshed(
    make_service: MakeService,
    make_provider: MakeProvider,
    sample_records: list[CompanyRecord],
    clock: FakeClock,
) -> None:
    provider = make_provider(sample_records)
    service = make_service(provider=provider)
    service.search("apple", limit=5)
    clock.advance(hours=25)
    _, source = service.search("apple", limit=5)
    assert provider.calls == 2
    assert (source.retrieved_at, source.is_stale) == (clock.now, False)


def test_failed_refresh_serves_stale_real_data_with_a_notice(
    make_service: MakeService,
    make_provider: MakeProvider,
    sample_records: list[CompanyRecord],
    clock: FakeClock,
) -> None:
    provider = make_provider(sample_records)
    service = make_service(provider=provider)
    service.search("apple", limit=5)  # cache filled
    provider.error = ProviderUnavailableError("SEC is down")
    clock.advance(hours=30)

    matches, source = service.search("apple", limit=5)

    assert matches[0].record.ticker == "AAPL"  # still real data...
    assert source.provider.is_mock is False
    assert source.is_stale is True  # ...clearly flagged as stale, with the reason
    assert source.notice is not None and "SEC is down" in source.notice


def test_failures_back_off_before_retrying(
    make_service: MakeService, make_provider: MakeProvider, clock: FakeClock
) -> None:
    provider = make_provider([], error=ProviderUnavailableError("offline"))
    service = make_service(provider=provider)
    service.search("a", limit=5)
    service.search("b", limit=5)
    assert provider.calls == 1  # the second request did not retry immediately
    clock.advance(minutes=6)
    service.search("c", limit=5)
    assert provider.calls == 2


def test_without_real_data_falls_back_to_flagged_mock_data(
    make_service: MakeService,
    make_provider: MakeProvider,
    session_factory: sessionmaker[Session],
) -> None:
    service = make_service(provider=make_provider([], error=ProviderUnavailableError("offline")))
    matches, source = service.search("demo", limit=10)

    assert source.provider.is_mock is True
    assert source.notice is not None and "offline" in source.notice
    assert matches and all(m.record.ticker.startswith("DEMO") for m in matches)
    assert all(m.record.cik is None for m in matches)
    assert cached_rows(session_factory) == 0  # mock data is never stored


def test_missing_user_agent_is_explained(make_service: MakeService) -> None:
    service = make_service(provider=None, disabled_reason="SEC_USER_AGENT is not set.")
    _, source = service.search("demo", limit=5)
    assert source.provider.is_mock is True
    assert source.notice is not None and "SEC_USER_AGENT" in source.notice


def test_cached_real_data_is_served_when_live_access_is_off(
    make_service: MakeService, make_provider: MakeProvider, sample_records: list[CompanyRecord]
) -> None:
    make_service(provider=make_provider(sample_records)).refresh()  # an earlier run filled it
    service = make_service(provider=None, disabled_reason="SEC_USER_AGENT is not set.")
    matches, source = service.search("apple", limit=5)
    assert matches[0].record.ticker == "AAPL"
    assert source.provider.is_mock is False


def test_mock_mode_never_serves_real_data(
    make_service: MakeService, make_provider: MakeProvider, sample_records: list[CompanyRecord]
) -> None:
    make_service(provider=make_provider(sample_records)).refresh()
    service = make_service(mode="mock", provider=make_provider(sample_records))
    matches, source = service.search("apple", limit=5)
    assert source.provider.is_mock is True
    assert matches == []
    assert source.notice is not None and "DATA_PROVIDER=mock" in source.notice


def test_refresh_replaces_the_whole_cache(
    make_service: MakeService,
    make_provider: MakeProvider,
    sample_records: list[CompanyRecord],
    session_factory: sessionmaker[Session],
) -> None:
    provider = make_provider(sample_records)
    service = make_service(provider=provider)
    service.refresh()
    provider.records = sample_records[:2]
    service.refresh()
    assert cached_rows(session_factory) == 2


def test_lookup_by_ticker(
    make_service: MakeService, make_provider: MakeProvider, sample_records: list[CompanyRecord]
) -> None:
    service = make_service(provider=make_provider(sample_records))
    brk, _ = service.get_company("brk.b")
    apple, _ = service.get_company("aapl")
    missing, source = service.get_company("ZZZZ")
    assert brk is not None and brk.ticker == "BRK-B"
    assert apple is not None and apple.cik == "0000320193"
    assert missing is None and source.provider.is_mock is False


@pytest.mark.parametrize(
    "query",
    [
        "a",
        "ms",
        "goo",
        "cola",
        "inc",
        "co",
        "brk.b",
        "apple",
        "zz",
        "ama",
        "at&t",
        "ross",
        "and",
        "mcdonald's",
        "jp morgan",
        "oreilly",
        "the coca-cola co",
    ],
)
@pytest.mark.parametrize("limit", [1, 3, 10])
def test_database_search_matches_ranking_the_full_list(
    make_service: MakeService,
    make_provider: MakeProvider,
    sample_records: list[CompanyRecord],
    query: str,
    limit: int,
) -> None:
    """The SQL shortcut (load only candidates) must give exactly the same answer as ranking
    every record in memory."""
    service = make_service(provider=make_provider(sample_records))
    via_database, _ = service.search(query, limit)
    in_memory = rank_companies(sample_records, query, limit)
    assert [m.record.ticker for m in via_database] == [m.record.ticker for m in in_memory]


def test_status_reports_coverage(
    make_service: MakeService, make_provider: MakeProvider, sample_records: list[CompanyRecord]
) -> None:
    service = make_service(provider=make_provider(sample_records))
    service.refresh()
    status = service.status()
    assert status.ticker_count == len(sample_records)
    assert status.company_count == len({r.cik for r in sample_records})
    assert sum(status.exchange_counts.values()) == len(sample_records)
    assert status.auto_refresh_enabled is True
    assert status.source.provider.is_mock is False
