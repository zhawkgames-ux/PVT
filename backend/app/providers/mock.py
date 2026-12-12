"""Mock company directory: FICTIONAL companies for offline development and tests.

Rules for mock data (docs/ARCHITECTURE.md, section 4):
  1. Names and tickers are invented and obviously fake ("Demo ... Inc.", "DEMO1"), so they
     can't be mistaken for real issuers.
  2. Mock records are never written to the database.
  3. Every response built from them has ``source.is_mock = true``, and the UI shows a MOCK badge.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime

from app.providers.base import CompanyProfile, CompanyRecord, ProviderInfo, Quote

MOCK_INFO = ProviderInfo(id="mock", name="Mock data (fictional)", is_mock=True)

_MOCK_COMPANIES: tuple[CompanyRecord, ...] = tuple(
    CompanyRecord(ticker=ticker, name=name, cik=None, exchange=None, source_rank=rank)
    for rank, (ticker, name) in enumerate(
        [
            ("DEMO1", "Demo Cloud Software Inc."),
            ("DEMO2", "Demo Consumer Brands Co."),
            ("DEMO3", "Demo Industrial Holdings Corp."),
            ("DEMO4", "Demo Regional Bancorp"),
            ("DEMO5", "Demo Energy Partners LP"),
            ("DEMO6", "Demo Biotherapeutics Inc."),
        ]
    )
)


class MockCompanyDirectoryProvider:
    """CompanyDirectoryProvider that returns the fictional companies above."""

    info = MOCK_INFO
    source_url = None

    def fetch_companies(self) -> list[CompanyRecord]:
        return list(_MOCK_COMPANIES)


_MOCK_PROFILES = {  # ticker -> sector, industry
    "DEMO1": ("Technology", "Demo Software"),
    "DEMO2": ("Manufacturing", "Demo Consumer Products"),
    "DEMO3": ("Manufacturing", "Demo Industrial Machinery"),
    "DEMO4": ("Finance", "Demo Regional Banks"),
    "DEMO5": ("Energy & Transportation", "Demo Oil & Gas"),
    "DEMO6": ("Life Sciences", "Demo Biotechnology"),
}


class MockCompanyProfileProvider:
    """CompanyProfileProvider for the fictional companies."""

    info = MOCK_INFO

    def profile_url(self, company: CompanyRecord) -> None:
        return None

    def fetch_profile(self, company: CompanyRecord) -> bytes:
        return json.dumps(_MOCK_PROFILES[company.ticker]).encode()

    def read_profile(self, content: bytes) -> CompanyProfile:
        sector, industry = json.loads(content)
        return CompanyProfile(sector=sector, industry=industry, sic_code=None)


_MOCK_PRICES = {  # in fictional US dollars, about 11 to 31 times earnings per share
    "DEMO1": 48.0,
    "DEMO2": 27.0,
    "DEMO3": 58.0,
    "DEMO4": 42.0,
    "DEMO5": 19.0,
    "DEMO6": 8.0,
}


class MockMarketDataProvider:
    """MarketDataProvider for the fictional companies. Each one is similar to all others."""

    info = MOCK_INFO
    is_configured = True

    def quote_url(self, company: CompanyRecord) -> None:
        return None

    def fetch_quote(self, company: CompanyRecord) -> bytes:
        return json.dumps(_MOCK_PRICES[company.ticker]).encode()

    def read_quote(self, content: bytes) -> Quote:
        return Quote(json.loads(content), "USD", datetime(2026, 1, 2, 21, tzinfo=UTC))

    def peers_url(self, company: CompanyRecord) -> None:
        return None

    def fetch_peers(self, company: CompanyRecord) -> bytes:
        return json.dumps(list(_MOCK_PRICES)).encode()

    def read_peers(self, content: bytes) -> list[str]:
        return json.loads(content)
