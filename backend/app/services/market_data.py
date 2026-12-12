"""Share prices and suggestions for similar companies.

Real companies get real prices or none: when the source fails and no earlier price is stored, the
error is passed on, and the user can enter a price. Mock prices only go with mock companies.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.providers.base import CompanyRecord, MarketDataProvider, Quote
from app.services.company_directory import CompanyDirectoryService
from app.services.document_cache import DocumentCache, DocumentId
from app.services.provenance import SourceReport

QUOTES = "quotes"
PEERS = "similar_companies"
MOST_SUGGESTIONS = 6


@dataclass(frozen=True, slots=True)
class PriceReport:
    quote: Quote
    notice: str | None  # set when the price couldn't be refreshed


class MarketDataService:
    def __init__(
        self,
        *,
        directory: CompanyDirectoryService,
        live_provider: MarketDataProvider,
        mock_provider: MarketDataProvider,
        quote_cache: DocumentCache,
        peer_cache: DocumentCache,
    ) -> None:
        self._directory = directory
        self._live = live_provider
        self._mock = mock_provider
        self._quotes = quote_cache
        self._peers = peer_cache

    @property
    def is_configured(self) -> bool:
        return self._live.is_configured

    @property
    def provider_name(self) -> str:
        return self._live.info.name

    def price(self, company: CompanyRecord, *, is_mock: bool) -> PriceReport | None:
        """The latest price, or None when the source doesn't know the company."""
        if is_mock:
            return PriceReport(self._mock.read_quote(self._mock.fetch_quote(company)), None)
        live = self._live
        document = self._quotes.get(
            DocumentId(live.info.id, QUOTES, company.ticker),
            live.quote_url(company) or "",
            lambda: live.fetch_quote(company),
        )
        if document.content is None:
            return None
        notice = None
        if document.is_stale:
            notice = f"This price couldn't be refreshed: {document.refresh_error}"
        return PriceReport(live.read_quote(document.content), notice)

    def similar_companies(self, ticker: str) -> tuple[list[CompanyRecord] | None, SourceReport]:
        """Suggested peers that the directory knows, or None for an unknown ticker."""
        company, report = self._directory.get_company(ticker)
        if company is None:
            return None, report
        if report.provider.is_mock:
            tickers = self._mock.read_peers(self._mock.fetch_peers(company))
        else:
            live = self._live
            document = self._peers.get(
                DocumentId(live.info.id, PEERS, company.ticker),
                live.peers_url(company) or "",
                lambda: live.fetch_peers(company),
            )
            tickers = live.read_peers(document.content) if document.content else []
        found: list[CompanyRecord] = []
        for other in tickers:
            record, _ = self._directory.get_company(other)
            if record and not any(is_same_company(record, r) for r in (company, *found)):
                found.append(record)
        return found[:MOST_SUGGESTIONS], report


def is_same_company(one: CompanyRecord, other: CompanyRecord) -> bool:
    """True for two share classes of one company, such as GOOG and GOOGL."""
    return one.ticker == other.ticker or (one.cik is not None and one.cik == other.cik)
