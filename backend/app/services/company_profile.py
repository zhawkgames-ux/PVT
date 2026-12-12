"""Company profile service: from a ticker to its sector and industry.

The directory finds the company, the matching provider supplies its profile, and real profiles go
through the document cache. As with financials, a real company never gets mock values.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.providers.base import CompanyProfile, CompanyProfileProvider, CompanyRecord
from app.services.company_directory import CompanyDirectoryService
from app.services.document_cache import DocumentCache, DocumentId
from app.services.provenance import SourceReport

DATASET = "company_profile"
NOTHING_KNOWN = CompanyProfile(sector=None, industry=None, sic_code=None)


@dataclass(frozen=True, slots=True)
class ProfileResult:
    company: CompanyRecord
    profile: CompanyProfile
    source: SourceReport


class CompanyProfileService:
    def __init__(
        self,
        *,
        directory: CompanyDirectoryService,
        live_provider: CompanyProfileProvider,
        mock_provider: CompanyProfileProvider,
        cache: DocumentCache,
    ) -> None:
        self._directory = directory
        self._live = live_provider
        self._mock = mock_provider
        self._cache = cache

    def get(self, ticker: str) -> tuple[ProfileResult | None, SourceReport]:
        """The profile for a ticker, or None when the directory doesn't know it.

        The second value describes the directory that was searched. Raises a ProviderError when
        the company exists but its profile can't be obtained.
        """
        record, directory_report = self._directory.get_company(ticker)
        if record is None:
            return None, directory_report
        if directory_report.provider.is_mock:
            profile = self._mock.read_profile(self._mock.fetch_profile(record))
            return ProfileResult(record, profile, directory_report), directory_report
        return self._live_profile(record), directory_report

    def _live_profile(self, record: CompanyRecord) -> ProfileResult:
        live = self._live
        url = live.profile_url(record)
        document = self._cache.get(
            DocumentId(live.info.id, DATASET, record.cik or record.ticker),
            url or "",
            lambda: live.fetch_profile(record),
        )
        notice = None
        if document.is_stale:
            notice = (
                f"This was downloaded {document.retrieved_at:%Y-%m-%d %H:%M} UTC and couldn't be "
                f"refreshed: {document.refresh_error}"
            )
        return ProfileResult(
            company=record,
            profile=live.read_profile(document.content) if document.content else NOTHING_KNOWN,
            source=SourceReport(
                provider=live.info,
                retrieved_at=document.retrieved_at,
                is_stale=document.is_stale,
                notice=notice,
                dataset_url=url,
            ),
        )
