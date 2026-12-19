"""System endpoints: liveness and data-source status."""

from __future__ import annotations

from fastapi import APIRouter

from app import __version__
from app.api.deps import DirectoryServiceDep, MarketServiceDep, ResearchServiceDep, SettingsDep
from app.schemas.common import DataSource
from app.schemas.research import AssistantModel
from app.schemas.status import CompanyDirectoryStatus, ExchangeCount, MarketDataStatus, SystemStatus

router = APIRouter(prefix="/api", tags=["system"])


@router.get("/health", summary="Liveness check")
def health() -> dict[str, str]:
    """Returns 200 while the API process is running.

    Touches neither the database nor the network.
    """
    return {"status": "ok"}


@router.get("/status", summary="Data-source status")
def system_status(
    settings: SettingsDep,
    directory: DirectoryServiceDep,
    market: MarketServiceDep,
    research: ResearchServiceDep,
) -> SystemStatus:
    """Which data source is active, how fresh it is, and how much it covers."""
    status = directory.status()
    return SystemStatus(
        version=__version__,
        environment=settings.environment,
        data_provider=settings.data_provider,
        public_mode=settings.public_mode,
        sec_user_agent_configured=settings.sec_user_agent_configured,
        company_directory=CompanyDirectoryStatus(
            source=DataSource.from_report(status.source),
            ticker_count=status.ticker_count,
            company_count=status.company_count,
            exchanges=[
                ExchangeCount(exchange=name, tickers=count)
                for name, count in status.exchange_counts.items()
            ],
            auto_refresh_enabled=status.auto_refresh_enabled,
            max_age_hours=directory.max_age.total_seconds() / 3600,
            last_error=status.last_error,
        ),
        market_data=MarketDataStatus(
            provider_name=market.provider_name, is_configured=market.is_configured
        ),
        assistant=AssistantModel.from_status(research.status()),
    )
