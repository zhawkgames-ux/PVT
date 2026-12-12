"""API models for company search and lookup."""

from __future__ import annotations

from pydantic import BaseModel, Field

from app.providers.base import CompanyRecord
from app.providers.sec_edgar import edgar_company_url
from app.schemas.common import DataSource
from app.services.company_search import MatchType, RankedMatch


class CompanySummary(BaseModel):
    ticker: str = Field(examples=["AAPL"])
    name: str = Field(examples=["Apple Inc."])
    cik: str | None = Field(
        examples=["0000320193"],
        description="SEC Central Index Key, 10 digits. Null for mock companies.",
    )
    exchange: str | None = Field(examples=["Nasdaq"], description="Null when the source has none.")


def _summary_fields(record: CompanyRecord) -> dict[str, str | None]:
    return {
        "ticker": record.ticker,
        "name": record.name,
        "cik": record.cik,
        "exchange": record.exchange,
    }


class CompanySearchResult(CompanySummary):
    match_type: MatchType = Field(description="Why this result matched; results are sorted by it.")

    @classmethod
    def from_match(cls, match: RankedMatch) -> CompanySearchResult:
        return cls(**_summary_fields(match.record), match_type=match.match_type)


class CompanySearchResponse(BaseModel):
    query: str
    results: list[CompanySearchResult]
    source: DataSource


class CompanyDetail(CompanySummary):
    edgar_url: str | None = Field(
        description="The company's filing index on SEC EDGAR. Null for mock companies."
    )

    @classmethod
    def from_record(cls, record: CompanyRecord) -> CompanyDetail:
        return cls(
            **_summary_fields(record),
            edgar_url=edgar_company_url(record.cik) if record.cik else None,
        )


class CompanyResponse(BaseModel):
    company: CompanyDetail
    source: DataSource
