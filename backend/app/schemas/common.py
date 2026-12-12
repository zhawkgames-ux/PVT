"""API models shared by several endpoints."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

from app.services.provenance import SourceReport


class DataSource(BaseModel):
    """Where a response's data came from.

    Every data response includes one. Read it before trusting a number.
    """

    provider_id: str = Field(
        examples=["sec_edgar"], description="Stable id of the source; 'mock' means fictional."
    )
    provider_name: str = Field(examples=["SEC EDGAR"])
    is_mock: bool = Field(description="True when the data is fictional demo data.")
    retrieved_at: datetime | None = Field(
        description="When the data was downloaded from the source (UTC). Null for mock data."
    )
    is_stale: bool = Field(description="True when cached data is older than its refresh window.")
    notice: str | None = Field(default=None, description="A caveat to show next to the data.")
    dataset_url: str | None = Field(default=None, description="The exact dataset used.")
    provider_url: str | None = Field(default=None, description="Where to verify the data.")

    @classmethod
    def from_report(cls, report: SourceReport) -> DataSource:
        return cls(
            provider_id=report.provider.id,
            provider_name=report.provider.name,
            is_mock=report.provider.is_mock,
            retrieved_at=report.retrieved_at,
            is_stale=report.is_stale,
            notice=report.notice,
            dataset_url=report.dataset_url,
            provider_url=report.provider.url,
        )
