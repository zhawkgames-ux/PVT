"""Shared test fixtures.

Tests never touch the network or the real database. The SEC is replaced by a fake provider or
by httpx2.MockTransport, the database is a temporary SQLite file, and time is a clock the test
controls.
With TEST_DATABASE_URL set to an empty PostgreSQL database, the tests use that instead (CI does).
"""

from __future__ import annotations

import json
import os
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings
from app.db.models import Base
from app.db.session import create_db_engine, create_session_factory, init_db
from app.main import PROFILE_MAX_AGE, Services, create_app
from app.providers.base import CompanyRecord, ProviderError
from app.providers.mock import (
    MockCompanyDirectoryProvider,
    MockCompanyProfileProvider,
    MockMarketDataProvider,
)
from app.providers.mock_fundamentals import MockFundamentalsProvider
from app.providers.sec_edgar import parse_ticker_directory
from app.services.annual_reports import AnnualReportService
from app.services.company_dcf import CompanyDcfService
from app.services.company_directory import CompanyDirectoryService
from app.services.company_financials import CompanyFinancialsService
from app.services.company_profile import CompanyProfileService
from app.services.company_research import CompanyResearchService
from app.services.document_cache import DocumentCache
from app.services.market_data import MarketDataService
from app.services.saved_models import SavedModelsService
from tests.fakes import (
    FakeAnnualReportProvider,
    FakeClock,
    FakeDirectoryProvider,
    FakeFundamentalsProvider,
    FakeLanguageModel,
    FakeMarketDataProvider,
    FakeProfileProvider,
)

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def sec_payload() -> dict[str, Any]:
    return json.loads((FIXTURES / "sec_company_tickers_exchange_sample.json").read_text())


@pytest.fixture
def sample_records(sec_payload: dict[str, Any]) -> list[CompanyRecord]:
    return parse_ticker_directory(sec_payload)


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock(datetime(2026, 1, 15, 12, 0, tzinfo=UTC))


@pytest.fixture
def session_factory(tmp_path: Path) -> Iterator[sessionmaker[Session]]:
    # A file, not memory: an in-memory database has one connection for all threads, and the
    # services that work on several threads at once (comps) would crash it now and then.
    url = os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{tmp_path / 'test.db'}"
    engine = create_db_engine(url)
    init_db(engine)
    yield create_session_factory(engine)
    with engine.begin() as connection:  # empty again for the next test
        for table in reversed(Base.metadata.sorted_tables):
            connection.execute(table.delete())
    engine.dispose()


@pytest.fixture
def make_provider() -> Callable[..., FakeDirectoryProvider]:
    def _make(
        records: list[CompanyRecord], error: ProviderError | None = None
    ) -> FakeDirectoryProvider:
        return FakeDirectoryProvider(records, error)

    return _make


@pytest.fixture
def make_service(
    session_factory: sessionmaker[Session], clock: FakeClock
) -> Callable[..., CompanyDirectoryService]:
    """Build services that share one in-memory database (like restarts of the same app)."""

    def _make(
        *,
        provider: FakeDirectoryProvider | None = None,
        mode: str = "sec",
        disabled_reason: str | None = None,
    ) -> CompanyDirectoryService:
        return CompanyDirectoryService(
            mode=mode,  # type: ignore[arg-type]
            session_factory=session_factory,
            live_provider=provider,
            mock_provider=MockCompanyDirectoryProvider(),
            max_age=timedelta(hours=24),
            live_disabled_reason=disabled_reason,
            clock=clock,
        )

    return _make


@pytest.fixture
def make_financials(
    session_factory: sessionmaker[Session], clock: FakeClock
) -> Callable[..., CompanyFinancialsService]:
    """Build financials services on the same in-memory database."""

    def _make(
        directory: CompanyDirectoryService, fundamentals: FakeFundamentalsProvider | None = None
    ) -> CompanyFinancialsService:
        return CompanyFinancialsService(
            directory=directory,
            live_provider=fundamentals or FakeFundamentalsProvider(),
            mock_provider=MockFundamentalsProvider(),
            cache=DocumentCache(
                session_factory, max_age=timedelta(hours=24), max_documents=10, clock=clock
            ),
            clock=clock,
        )

    return _make


@pytest.fixture
def make_client(
    make_service: Callable[..., CompanyDirectoryService],
    make_financials: Callable[..., CompanyFinancialsService],
    session_factory: sessionmaker[Session],
    clock: FakeClock,
) -> Callable[..., TestClient]:
    """A TestClient for a fully wired app whose services use the fakes above."""

    def _make(
        *,
        raise_server_exceptions: bool = True,
        fundamentals: FakeFundamentalsProvider | None = None,
        profiles: FakeProfileProvider | None = None,
        market: FakeMarketDataProvider | None = None,
        reports: FakeAnnualReportProvider | None = None,
        model: FakeLanguageModel | None = None,
        public: bool = False,
        **service_kwargs: Any,
    ) -> TestClient:
        settings = Settings(
            _env_file=None,  # ignore the developer's backend/.env
            environment="test",
            data_provider=service_kwargs.get("mode", "sec"),
            sec_user_agent="Test Suite test@example.com",
            database_url="sqlite://",
            public_mode=public,
        )
        directory = make_service(**service_kwargs)
        profile_service = CompanyProfileService(
            directory=directory,
            live_provider=profiles or FakeProfileProvider(),
            mock_provider=MockCompanyProfileProvider(),
            cache=DocumentCache(
                session_factory, max_age=PROFILE_MAX_AGE, max_documents=10, clock=clock
            ),
        )
        cache = DocumentCache(
            session_factory, max_age=timedelta(minutes=15), max_documents=10, clock=clock
        )
        market_service = MarketDataService(
            directory=directory,
            live_provider=market or FakeMarketDataProvider(),
            mock_provider=MockMarketDataProvider(),
            quote_cache=cache,
            peer_cache=cache,
        )
        financials = make_financials(directory, fundamentals)
        saved_models = SavedModelsService(directory, session_factory, clock=clock)
        dcf = CompanyDcfService(financials)
        research = CompanyResearchService(
            financials=financials,
            dcf=dcf,
            saved_models=saved_models,
            reports=AnnualReportService(reports or FakeAnnualReportProvider(), cache),
            model=model or FakeLanguageModel(),
            session_factory=session_factory,
            daily_limit=3,
            clock=clock,
        )
        app = create_app(
            settings,
            services=Services(
                directory, financials, profile_service, market_service, saved_models, dcf, research
            ),
            refresh_on_startup=False,
        )
        return TestClient(app, raise_server_exceptions=raise_server_exceptions)

    return _make
