"""The text of a company's latest annual report, by section."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from pydantic import BaseModel

from app.filings.annual_report import SectionId
from app.providers.base import AnnualReportProvider, CompanyRecord
from app.services.document_cache import DocumentCache, DocumentId

# Sections are cut out before storing. A change to how they are found needs a new number here, so
# that stored copies are downloaded again.
DATASET = "annual_report_v1"


class ReportSection(BaseModel):
    id: SectionId
    paragraphs: list[str]


class AnnualReport(BaseModel):
    form: str
    accession: str
    filed: date
    period_end: date
    url: str  # the document itself
    sections: list[ReportSection]


@dataclass(frozen=True, slots=True)
class ReportResult:
    report: AnnualReport | None  # None when the company has none
    is_stale: bool = False


class AnnualReportService:
    def __init__(self, provider: AnnualReportProvider, cache: DocumentCache) -> None:
        self._provider = provider
        self._cache = cache

    def get(self, company: CompanyRecord, *, is_mock: bool) -> ReportResult:
        """Raises a ProviderError when the report can't be obtained. Mock companies have none."""
        if is_mock or company.cik is None:
            return ReportResult(None)
        document = self._cache.get(
            DocumentId(self._provider.info.id, DATASET, company.cik),
            self._provider.annual_report_url(company) or "",
            lambda: self._provider.fetch_annual_report(company),
        )
        if document.content is None:
            return ReportResult(None)
        report = AnnualReport.model_validate_json(document.content)
        return ReportResult(report, document.is_stale)
