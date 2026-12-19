"""Application settings, read from environment variables.

For local development the values can live in ``backend/.env`` (git-ignored). See
``backend/.env.example`` for every option with an explanation. Nothing personal or secret is
hard-coded in the source.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DATABASE_URL = f"sqlite:///{BACKEND_DIR / 'data' / 'terminal.db'}"

DataProviderName = Literal["sec", "mock"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    environment: Literal["development", "test", "production"] = "development"

    public_mode: bool = Field(
        default=False,
        description=(
            "For a version anyone can open: nothing is saved, the assistant and Finnhub prices are "
            "off (they cost money or may not be shown to others), whatever keys are set."
        ),
    )

    data_provider: DataProviderName = Field(
        default="sec",
        description=(
            "'sec' serves real SEC EDGAR data (mock data only as a labelled fallback when no "
            "real data is available). 'mock' serves fictional demo data only."
        ),
    )

    sec_user_agent: str = Field(
        default="",
        description="Identifies you to the SEC (fair-access policy): 'Name email@domain'.",
    )
    sec_timeout_seconds: float = Field(default=15.0, gt=0)

    finnhub_api_key: str = Field(
        default="",
        repr=False,  # so that printing the settings can't reveal it
        description="Free key for share prices. Without it, prices are entered by hand.",
    )
    quote_max_age_minutes: float = Field(default=15.0, gt=0)

    anthropic_api_key: str = Field(
        default="",
        repr=False,
        description="Key for the research assistant. Each question is billed to its owner.",
    )
    research_model: str = "claude-opus-5-5"
    research_daily_limit: int = Field(
        default=20, ge=0, description="Most questions within 24 hours, as a limit on costs."
    )

    directory_max_age_hours: float = Field(default=24.0, gt=0)
    financials_max_age_hours: float = Field(default=24.0, gt=0)
    financials_cache_max_companies: int = Field(
        default=300,
        ge=1,
        description="Oldest downloads are dropped beyond this many (about 0.5 MB each).",
    )

    database_url: str = DEFAULT_DATABASE_URL

    @property
    def sec_user_agent_configured(self) -> bool:
        return bool(self.sec_user_agent.strip())


@lru_cache
def get_settings() -> Settings:
    """Read the settings once per process and reuse them."""
    return Settings()
