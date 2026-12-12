"""Provider interfaces: the contract every external data source follows.

Capabilities are split into small interfaces instead of one large "FinancialDataProvider"
class. The SEC offers a company directory and reported financials but no share prices, and a
market-data API may offer the reverse. Small interfaces let us combine sources without fake
"not implemented" methods (docs/DECISIONS.md, D5).

Available now
    CompanyDirectoryProvider    who exists: ticker, name, CIK, exchange        (Phase 1)
    FundamentalsProvider        reported financial-statement facts             (Phase 2)
    CompanyProfileProvider      sector and industry                            (Phase 2)

Added in the phase that needs them, not before
    MarketDataProvider          share prices for market cap and multiples      (Phase 4)
    FilingDocumentsProvider     filing text for the research assistant         (Phase 6)
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True, slots=True)
class ProviderInfo:
    """Identity of a data source. It travels with every API response as provenance."""

    id: str  # stable machine id, e.g. "sec_edgar" or "mock"
    name: str  # human-readable, e.g. "SEC EDGAR"
    is_mock: bool  # True only for fictional demo data
    url: str | None = None  # where a person can verify the data


@dataclass(frozen=True, slots=True)
class CompanyRecord:
    """One listed security in a company directory. Identity data only, no financials."""

    ticker: str  # as published by the source, e.g. "BRK-B"
    name: str
    cik: str | None  # SEC Central Index Key, zero-padded to 10 digits; None for mock companies
    exchange: str | None  # e.g. "Nasdaq"; None when the source doesn't say
    source_rank: int  # position in the source's list (0 = first); used only to break ties


@dataclass(frozen=True, slots=True)
class CompanyProfile:
    """What kind of business a company is. None means that the source doesn't say."""

    sector: str | None  # broad group, e.g. "Technology"
    industry: str | None  # e.g. "Electronic Computers"
    sic_code: str | None  # Standard Industrial Classification, e.g. "3571"


class ProviderError(Exception):
    """Base class for every data-provider failure."""


class ProviderNotConfiguredError(ProviderError):
    """Required configuration (such as SEC_USER_AGENT) is missing."""


class ProviderUnavailableError(ProviderError):
    """The source could not be reached, timed out, or answered with an HTTP error."""


class ProviderDataError(ProviderError):
    """The source answered, but not in the format we expected."""


class ProviderNotFoundError(ProviderError):
    """The source answered that it has nothing for what we asked. This is not an outage."""


class CompanyDirectoryProvider(Protocol):
    """A source that can list every company (security) it covers."""

    info: ProviderInfo
    source_url: str | None  # the exact dataset, recorded as provenance

    def fetch_companies(self) -> list[CompanyRecord]:
        """Return the full directory. Raise a ProviderError subclass on failure."""
        ...


class FundamentalsProvider(Protocol):
    """A source of reported financial-statement facts, with one document per filer.

    Documents use the layout of the SEC's Company Facts API: tag, then unit, then a list of dated
    values with the filing each one came from. ``app/financials`` turns that into standard metrics.
    """

    info: ProviderInfo

    def filer_ids(self, company: CompanyRecord) -> tuple[str, ...]:
        """Ids of the filers whose documents make up this company's history, current filer first.

        Almost always one. A company that moved under a new holding company has two.
        """
        ...

    def company_facts_url(self, filer_id: str) -> str | None:
        """Where the document can be downloaded, recorded as provenance."""
        ...

    def fetch_company_facts(self, filer_id: str) -> bytes:
        """Download the document as JSON text.

        Raise ProviderNotFoundError when the source has no financial data for this filer, or
        another ProviderError subclass on failure.
        """
        ...


class CompanyProfileProvider(Protocol):
    """A source that says which sector and industry a company belongs to."""

    info: ProviderInfo

    def profile_url(self, company: CompanyRecord) -> str | None:
        """Where the profile can be downloaded, recorded as provenance."""
        ...

    def fetch_profile(self, company: CompanyRecord) -> bytes:
        """Download the profile as JSON text. Raise a ProviderError subclass on failure."""
        ...

    def read_profile(self, content: bytes) -> CompanyProfile:
        """Interpret what ``fetch_profile`` returned, which may come from the cache."""
        ...
