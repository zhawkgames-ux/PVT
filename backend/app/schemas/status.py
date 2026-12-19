"""API models for the system status endpoint."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from app.config import DataProviderName
from app.schemas.common import DataSource
from app.schemas.research import AssistantModel


class ExchangeCount(BaseModel):
    exchange: str = Field(examples=["Nasdaq"])
    tickers: int


class CompanyDirectoryStatus(BaseModel):
    source: DataSource
    ticker_count: int = Field(description="Tickers in the active directory.")
    company_count: int = Field(description="Distinct companies; some have several share classes.")
    exchanges: list[ExchangeCount]
    auto_refresh_enabled: bool = Field(description="False when SEC access isn't configured.")
    max_age_hours: float
    last_error: str | None = Field(description="Why refreshing isn't working, if it isn't.")


class MarketDataStatus(BaseModel):
    provider_name: str = Field(examples=["Finnhub"])
    is_configured: bool = Field(description="False while the API key is missing or malformed.")


class SystemStatus(BaseModel):
    status: Literal["ok"] = "ok"
    version: str
    environment: str
    data_provider: DataProviderName
    public_mode: bool = Field(
        description="Saving, the assistant and live prices are off, for a version anyone can open."
    )
    sec_user_agent_configured: bool
    company_directory: CompanyDirectoryStatus
    market_data: MarketDataStatus
    assistant: AssistantModel
