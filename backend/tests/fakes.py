"""Test doubles shared by the test modules (kept out of conftest.py so tests can import them)."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any

from app.providers.base import (
    CompanyProfile,
    CompanyRecord,
    ProviderError,
    ProviderNotFoundError,
    Quote,
)
from app.providers.claude import AnswerFormat, ClaimFormat, ModelAnswer, Usage
from app.providers.finnhub import FINNHUB_INFO
from app.providers.sec_edgar import (
    SEC_COMPANY_FACTS_URL,
    SEC_EDGAR_INFO,
    SEC_SUBMISSIONS_URL,
    SEC_TICKER_DIRECTORY_URL,
    parse_company_profile,
)


class FakeClock:
    """A clock the test controls, so 'wait 25 hours' takes no time at all."""

    def __init__(self, start: datetime) -> None:
        self.now = start

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **delta: float) -> None:
        self.now += timedelta(**delta)


class FakeDirectoryProvider:
    """Stands in for the SEC: returns fixed records (or raises) and counts its calls."""

    info = SEC_EDGAR_INFO
    source_url = SEC_TICKER_DIRECTORY_URL

    def __init__(self, records: list[CompanyRecord], error: ProviderError | None = None) -> None:
        self.records = records
        self.error = error
        self.calls = 0

    def fetch_companies(self) -> list[CompanyRecord]:
        self.calls += 1
        if self.error is not None:
            raise self.error
        return list(self.records)


class FakeFundamentalsProvider:
    """Stands in for the SEC's Company Facts API: one document per CIK."""

    info = SEC_EDGAR_INFO

    def __init__(
        self, documents: dict[str, dict[str, Any]] | None = None, error: ProviderError | None = None
    ) -> None:
        self.documents = documents or {}
        self.error = error
        self.predecessors: dict[str, str] = {}
        self.calls: list[str] = []

    def filer_ids(self, company: CompanyRecord) -> tuple[str, ...]:
        if company.cik is None:
            return ()
        previous = self.predecessors.get(company.cik)
        return (company.cik, previous) if previous else (company.cik,)

    def company_facts_url(self, filer_id: str) -> str:
        return SEC_COMPANY_FACTS_URL.format(cik=filer_id)

    def fetch_company_facts(self, filer_id: str) -> bytes:
        self.calls.append(filer_id)
        if self.error is not None:
            raise self.error
        if filer_id not in self.documents:
            raise ProviderNotFoundError(f"The SEC has nothing for {filer_id}.")
        return json.dumps(self.documents[filer_id]).encode()


class FakeProfileProvider:
    """Stands in for the SEC's submissions API: one document per CIK."""

    info = SEC_EDGAR_INFO

    def __init__(
        self, documents: dict[str, dict[str, Any]] | None = None, error: Exception | None = None
    ) -> None:
        self.documents = documents or {}
        self.error = error
        self.calls: list[str] = []

    def profile_url(self, company: CompanyRecord) -> str:
        return SEC_SUBMISSIONS_URL.format(cik=company.cik)

    def fetch_profile(self, company: CompanyRecord) -> bytes:
        self.calls.append(company.ticker)
        if self.error is not None:
            raise self.error
        if company.cik not in self.documents:
            raise ProviderNotFoundError(f"The SEC has nothing for {company.ticker}.")
        return json.dumps(self.documents[company.cik]).encode()

    def read_profile(self, content: bytes) -> CompanyProfile:
        return parse_company_profile(json.loads(content))


class FakeMarketDataProvider:
    """Stands in for Finnhub: one price per ticker, and one list of similar companies."""

    info = FINNHUB_INFO
    is_configured = True

    def __init__(
        self,
        prices: dict[str, float] | None = None,
        peers: list[str] | None = None,
        error: ProviderError | None = None,
    ) -> None:
        self.prices = prices or {}
        self.peers = peers or []
        self.error = error
        self.as_of = datetime(2026, 1, 14, 21, tzinfo=UTC)
        self.calls: list[str] = []

    def quote_url(self, company: CompanyRecord) -> str:
        return f"https://example.test/quote/{company.ticker}"

    def fetch_quote(self, company: CompanyRecord) -> bytes:
        self.calls.append(company.ticker)
        if self.error is not None:
            raise self.error
        if company.ticker not in self.prices:
            raise ProviderNotFoundError(f"No price for {company.ticker}.")
        return json.dumps(self.prices[company.ticker]).encode()

    def read_quote(self, content: bytes) -> Quote:
        return Quote(json.loads(content), "USD", self.as_of)

    def peers_url(self, company: CompanyRecord) -> str:
        return f"https://example.test/peers/{company.ticker}"

    def fetch_peers(self, company: CompanyRecord) -> bytes:
        if self.error is not None:
            raise self.error
        return json.dumps(self.peers).encode()

    def read_peers(self, content: bytes) -> list[str]:
        return json.loads(content)


class FakeAnnualReportProvider:
    """Stands in for the 10-K documents on EDGAR: one report per CIK."""

    info = SEC_EDGAR_INFO

    def __init__(
        self, reports: dict[str, dict[str, Any]] | None = None, error: ProviderError | None = None
    ) -> None:
        self.reports = reports or {}
        self.error = error

    def annual_report_url(self, company: CompanyRecord) -> str:
        return SEC_SUBMISSIONS_URL.format(cik=company.cik)

    def fetch_annual_report(self, company: CompanyRecord) -> bytes:
        if self.error is not None:
            raise self.error
        if company.cik not in self.reports:
            raise ProviderNotFoundError("No annual report.")
        return json.dumps(self.reports[company.cik]).encode()


class FakeLanguageModel:
    """Answers with fixed claims, given as (text, quotes), and keeps what it was asked."""

    name = "test-model"

    def __init__(
        self,
        claims: list[tuple[str, list[str]]] | None = None,
        *,
        answered: bool = True,
        error: ProviderError | None = None,
        is_configured: bool = True,
    ) -> None:
        self.claims = claims or []
        self.answered = answered
        self.error = error
        self.is_configured = is_configured
        self.requests: list[dict[str, str]] = []

    def ask(
        self, *, instructions: str, sources: str, question: str, more_to_come: bool
    ) -> ModelAnswer:
        self.requests.append(
            {"instructions": instructions, "sources": sources, "question": question}
        )
        if self.error is not None:
            raise self.error
        claims = [ClaimFormat(text=text, quotes=quotes) for text, quotes in self.claims]
        return ModelAnswer(
            AnswerFormat(answered=self.answered, claims=claims), self.name, Usage(1000, 200, 0.01)
        )
