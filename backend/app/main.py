"""FastAPI application factory and wiring (the "composition root").

Start the API from ``backend/`` (or run ``make dev-backend`` from the repository root):

    .venv/bin/uvicorn app.main:create_app --factory --reload --port 8000

``--factory`` tells uvicorn to call ``create_app()`` itself. Importing this module therefore has
no side effects: a test that imports it doesn't create a database file.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import timedelta

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse

from app import __version__
from app.api.routes import companies, health, research, saved, valuation
from app.config import Settings, get_settings
from app.db.session import create_db_engine, create_session_factory, init_db
from app.providers.base import CompanyDirectoryProvider, ProviderNotConfiguredError
from app.providers.claude import ClaudeModel
from app.providers.finnhub import FinnhubProvider
from app.providers.mock import (
    MockCompanyDirectoryProvider,
    MockCompanyProfileProvider,
    MockMarketDataProvider,
)
from app.providers.mock_fundamentals import MockFundamentalsProvider
from app.providers.sec_edgar import (
    SecAnnualReportProvider,
    SecCompanyDirectoryProvider,
    SecEdgarClient,
    SecFundamentalsProvider,
    SecProfileProvider,
)
from app.services.annual_reports import AnnualReportService
from app.services.company_comps import CompsService
from app.services.company_dcf import CompanyDcfService
from app.services.company_directory import CompanyDirectoryService
from app.services.company_financials import CompanyFinancialsService
from app.services.company_profile import CompanyProfileService
from app.services.company_research import CompanyResearchService
from app.services.company_valuation import CompanyValuationService
from app.services.document_cache import DocumentCache
from app.services.market_data import MarketDataService
from app.services.saved_models import SavedModelsService

logger = logging.getLogger(__name__)

# A company's industry hardly ever changes, and a stored profile takes about 1 KB.
PROFILE_MAX_AGE = timedelta(days=7)
PROFILE_CACHE_SIZE = 10_000
# Finnhub's limit is per minute, so a refused request is worth another try soon.
MARKET_DATA_BACKOFF = timedelta(minutes=1)
MARKET_DATA_CACHE_SIZE = 500


@dataclass(frozen=True, slots=True)
class Services:
    """What the API routes work with."""

    directory: CompanyDirectoryService
    financials: CompanyFinancialsService
    profiles: CompanyProfileService
    market: MarketDataService
    saved_models: SavedModelsService
    dcf: CompanyDcfService
    research: CompanyResearchService


def build_services(settings: Settings) -> Services:
    """Pick the concrete providers for the configured settings and connect them."""
    engine = create_db_engine(settings.database_url)
    init_db(engine)
    session_factory = create_session_factory(engine)

    # One client for everything, because the SEC's request limit applies to all of it together.
    client: SecEdgarClient | None = None
    directory_provider: CompanyDirectoryProvider | None = None
    disabled_reason: str | None = None
    if settings.data_provider == "sec":
        try:
            client = SecEdgarClient(settings.sec_user_agent, timeout=settings.sec_timeout_seconds)
            directory_provider = SecCompanyDirectoryProvider(client)
        except ProviderNotConfiguredError as exc:
            disabled_reason = str(exc)
            logger.warning("Live SEC data is disabled: %s", exc)

    directory = CompanyDirectoryService(
        mode=settings.data_provider,
        session_factory=session_factory,
        live_provider=directory_provider,
        mock_provider=MockCompanyDirectoryProvider(),
        max_age=timedelta(hours=settings.directory_max_age_hours),
        live_disabled_reason=disabled_reason,
    )
    financials = CompanyFinancialsService(
        directory=directory,
        live_provider=SecFundamentalsProvider(client, disabled_reason=disabled_reason or ""),
        mock_provider=MockFundamentalsProvider(),
        cache=DocumentCache(
            session_factory,
            max_age=timedelta(hours=settings.financials_max_age_hours),
            max_documents=settings.financials_cache_max_companies,
        ),
    )
    profiles = CompanyProfileService(
        directory=directory,
        live_provider=SecProfileProvider(client, disabled_reason=disabled_reason or ""),
        mock_provider=MockCompanyProfileProvider(),
        cache=DocumentCache(
            session_factory, max_age=PROFILE_MAX_AGE, max_documents=PROFILE_CACHE_SIZE
        ),
    )
    market = MarketDataService(
        directory=directory,
        live_provider=FinnhubProvider("" if settings.public_mode else settings.finnhub_api_key),
        mock_provider=MockMarketDataProvider(),
        quote_cache=DocumentCache(
            session_factory,
            max_age=timedelta(minutes=settings.quote_max_age_minutes),
            max_documents=MARKET_DATA_CACHE_SIZE,
            failure_backoff=MARKET_DATA_BACKOFF,
        ),
        peer_cache=DocumentCache(
            session_factory,
            max_age=PROFILE_MAX_AGE,
            max_documents=MARKET_DATA_CACHE_SIZE,
            failure_backoff=MARKET_DATA_BACKOFF,
        ),
    )
    saved_models = SavedModelsService(directory, session_factory)
    dcf = CompanyDcfService(financials)
    research = CompanyResearchService(
        financials=financials,
        dcf=dcf,
        saved_models=saved_models,
        reports=AnnualReportService(
            SecAnnualReportProvider(client, disabled_reason=disabled_reason or ""),
            DocumentCache(
                session_factory,
                max_age=PROFILE_MAX_AGE,
                max_documents=settings.financials_cache_max_companies,
            ),
        ),
        model=ClaudeModel(
            "" if settings.public_mode else settings.anthropic_api_key, settings.research_model
        ),
        session_factory=session_factory,
        daily_limit=settings.research_daily_limit,
    )
    return Services(directory, financials, profiles, market, saved_models, dcf, research)


def create_app(
    settings: Settings | None = None,
    *,
    services: Services | None = None,
    refresh_on_startup: bool = True,
) -> FastAPI:
    """Build the API. Tests pass their own settings and services; uvicorn passes nothing."""
    _configure_logging()
    settings = settings or get_settings()
    services = services or build_services(settings)
    directory = services.directory

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        if refresh_on_startup:
            # Refresh in a background thread so the API starts immediately even when the SEC
            # is slow or unreachable. Requests that arrive meanwhile wait for it to finish.
            threading.Thread(
                target=directory.ensure_fresh, name="directory-refresh", daemon=True
            ).start()
        yield
        directory.close()

    app = FastAPI(
        title="Valuation Terminal API",
        version=__version__,
        summary="Company data, financial analysis and valuation models.",
        # Under /api so the docs travel through the same Next.js proxy as the data.
        docs_url="/api/docs",
        redoc_url=None,
        openapi_url="/api/openapi.json",
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.directory_service = directory
    app.state.financials_service = services.financials
    comps = CompsService(services.financials, services.market)
    app.state.dcf_service = services.dcf
    app.state.research_service = services.research
    app.state.profile_service = services.profiles
    app.state.market_service = services.market
    app.state.comps_service = comps
    app.state.saved_models_service = services.saved_models
    app.state.valuation_service = CompanyValuationService(
        services.dcf, comps, services.market, services.saved_models
    )
    app.include_router(health.router)
    app.include_router(companies.router)
    app.include_router(research.router)
    app.include_router(saved.router)
    app.include_router(valuation.router)

    @app.get("/", include_in_schema=False)
    def root() -> RedirectResponse:
        return RedirectResponse(url="/api/docs")

    @app.exception_handler(Exception)
    async def unhandled_error(_: Request, __: Exception) -> JSONResponse:
        # Uvicorn still logs the full traceback. Clients get JSON in the same
        # {"detail": ...} shape as every other error, never an HTML page or a stack trace.
        return JSONResponse(
            status_code=500,
            content={"detail": "Internal server error. See the API logs for details."},
        )

    return app


def _configure_logging() -> None:
    # Uvicorn configures only its own loggers. Give ours a handler too (no-op if one exists).
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)-7s %(name)s: %(message)s"
    )
    logging.getLogger("httpx2").setLevel(logging.WARNING)  # it logs every request at INFO
