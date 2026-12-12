"""Mock company directory: FICTIONAL companies for offline development and tests.

Rules for mock data (docs/ARCHITECTURE.md, section 4):
  1. Names and tickers are invented and obviously fake ("Demo ... Inc.", "DEMO1"), so they
     can't be mistaken for real issuers.
  2. Mock records are never written to the database.
  3. Every response built from them has ``source.is_mock = true``, and the UI shows a MOCK badge.
"""

from __future__ import annotations

from app.providers.base import CompanyRecord, ProviderInfo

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
