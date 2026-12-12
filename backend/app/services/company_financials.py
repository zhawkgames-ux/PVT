"""Company financials service: from a ticker to standardized statements.

Steps
1. The company directory turns the ticker into a company, real or (in mock mode) fictional.
2. The matching provider supplies the company's reported facts. Real ones go through the cache.
3. ``app/financials`` maps the facts to standard metrics, checks them and calculates ratios.

A real company's figures come from the SEC or not at all. If the SEC can't be reached and no
earlier copy is stored, the error is passed on: mock figures never fill the gap.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, Literal

from app.financials.checks import check_statements, describe_record
from app.financials.facts import CompanyFacts, FactsFormatError, read_company_facts
from app.financials.periods import PERIOD_TAGS, build_history
from app.financials.picks import Note
from app.financials.ratios import RatioCell, calculate_ratios
from app.financials.rules import RULE_TAGS
from app.financials.statements import Statements, annual_statements, quarterly_statements
from app.providers.base import (
    CompanyRecord,
    FundamentalsProvider,
    ProviderDataError,
)
from app.services.company_directory import CompanyDirectoryService
from app.services.document_cache import Document, DocumentCache, DocumentId
from app.services.provenance import SourceReport

DATASET = "company_facts"
Frequency = Literal["annual", "quarterly"]


class FinancialsStatus(StrEnum):
    AVAILABLE = "available"
    NO_DATA = "no_data"  # the source has no financial data for this company
    IFRS_ONLY = "ifrs_only"  # reported under accounting rules we can't map yet
    NO_REPORTS = "no_reports"  # data exists, but no full report of the requested kind


@dataclass(frozen=True, slots=True)
class CompanyFinancials:
    company: CompanyRecord
    frequency: Frequency
    status: FinancialsStatus
    message: str | None  # why there are no figures; None when there are
    source: SourceReport
    currency: str | None = None
    statements: Statements | None = None
    ratios: Mapping[str, tuple[RatioCell, ...]] | None = None
    notes: tuple[Note, ...] = ()
    total_periods: int = 0  # how many there are in all, when only the latest are returned


@dataclass(frozen=True, slots=True)
class CompanyDocuments:
    """A company's reported facts, not yet read. ``documents`` pairs filer ids with JSON."""

    company: CompanyRecord
    documents: list[tuple[str, bytes]]
    source: SourceReport

    def read(self, more_tags: frozenset[str] = frozenset()) -> CompanyFacts:
        try:
            parsed: list[tuple[str, dict[str, Any]]] = [
                (filer_id, json.loads(content)) for filer_id, content in self.documents
            ]
            return read_company_facts(parsed, RULE_TAGS | PERIOD_TAGS | more_tags)
        except (ValueError, FactsFormatError) as exc:
            raise ProviderDataError(f"The financial data can't be read: {exc}") from exc


class CompanyFinancialsService:
    def __init__(
        self,
        *,
        directory: CompanyDirectoryService,
        live_provider: FundamentalsProvider,
        mock_provider: FundamentalsProvider,
        cache: DocumentCache,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._directory = directory
        self._live = live_provider
        self._mock = mock_provider
        self._cache = cache
        self._clock = clock

    def get(
        self, ticker: str, frequency: Frequency, limit: int
    ) -> tuple[CompanyFinancials | None, SourceReport]:
        """Financials for a ticker, or None when the directory doesn't know it.

        The second value describes the directory that was searched. Raises a ProviderError when
        the company exists but its data can't be obtained.
        """
        found, directory_report = self.documents(ticker)
        if found is None:
            return None, directory_report
        return self._build(found, frequency, limit), directory_report

    def documents(self, ticker: str) -> tuple[CompanyDocuments | None, SourceReport]:
        """The company's reported facts as the source delivers them. Raises like ``get``."""
        record, directory_report = self._directory.get_company(ticker)
        if record is None:
            return None, directory_report
        if directory_report.provider.is_mock:
            documents = [
                (filer_id, self._mock.fetch_company_facts(filer_id))
                for filer_id in self._mock.filer_ids(record)
            ]
            source = directory_report
        else:
            documents, source = self._live_documents(record)
        return CompanyDocuments(record, documents, source), directory_report

    # ------------------------------------------------------------------- internals

    def _live_documents(
        self, record: CompanyRecord
    ) -> tuple[list[tuple[str, bytes]], SourceReport]:
        live = self._live
        stored: list[tuple[str, Document]] = []
        for filer_id in live.filer_ids(record):
            document = self._cache.get(
                DocumentId(live.info.id, DATASET, filer_id),
                live.company_facts_url(filer_id) or "",
                lambda filer_id=filer_id: live.fetch_company_facts(filer_id),
            )
            stored.append((filer_id, document))
        contents = [(filer_id, doc.content) for filer_id, doc in stored if doc.content is not None]
        url = live.company_facts_url(stored[0][0]) if stored else None
        return contents, self._describe([doc for _, doc in stored], url)

    def _describe(self, documents: list[Document], url: str | None) -> SourceReport:
        retrieved_at = min((doc.retrieved_at for doc in documents), default=None)
        stale = [doc for doc in documents if doc.is_stale]
        notice = None
        if stale and retrieved_at is not None:
            notice = (
                f"These figures were downloaded {retrieved_at:%Y-%m-%d %H:%M} UTC and couldn't "
                f"be refreshed: {stale[0].refresh_error}"
            )
        return SourceReport(
            provider=self._live.info,
            retrieved_at=retrieved_at,
            is_stale=bool(stale),
            notice=notice,
            dataset_url=url,
        )

    def _build(
        self, found: CompanyDocuments, frequency: Frequency, limit: int
    ) -> CompanyFinancials:
        record, source = found.company, found.source
        empty = CompanyFinancials(record, frequency, FinancialsStatus.NO_DATA, None, source)
        if not found.documents:
            return replace(empty, message=no_data_message(source))
        company = found.read()
        history = build_history(company)
        is_annual = frequency == "annual"
        statements = annual_statements(history) if is_annual else quarterly_statements(history)
        if not statements.periods:
            status, message = why_empty(company, frequency, has_years=bool(history.years))
            return replace(empty, status=status, message=message)

        checked = check_statements(statements, history)
        ratios = calculate_ratios(checked, history)
        shown = checked.latest(limit)
        return CompanyFinancials(
            company=record,
            frequency=frequency,
            status=FinancialsStatus.AVAILABLE,
            message=None,
            source=source,
            currency=company.currency,
            statements=shown,
            ratios={ratio_id: cells[-limit:] for ratio_id, cells in ratios.items()},
            notes=describe_record(
                company, history, since=shown.periods[0].start, today=self._clock().date()
            ),
            total_periods=len(statements.periods),
        )


def no_data_message(source: SourceReport) -> str:
    return (
        f"{source.provider.name} has no financial data for this company. That is normal for "
        "funds and for companies that were listed very recently."
    )


def why_empty(
    company: CompanyFacts, frequency: Frequency, *, has_years: bool
) -> tuple[FinancialsStatus, str]:
    if frequency == "quarterly" and has_years:
        return (
            FinancialsStatus.NO_REPORTS,
            "This company files no quarterly reports with the SEC. Foreign companies only have "
            "to file an annual one.",
        )
    if company.latest_ifrs_date is not None:
        return (
            FinancialsStatus.IFRS_ONLY,
            "This company reports under international accounting rules (IFRS). They use a "
            "different set of tags, which this app can't translate yet.",
        )
    return (
        FinancialsStatus.NO_REPORTS,
        "The SEC's data has no complete annual or quarterly report from this company yet. That "
        "is normal for newly listed companies and for funds.",
    )
