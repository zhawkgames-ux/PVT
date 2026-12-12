"""Company DCF service: from a ticker to a first valuation with derived assumptions."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum

from app.finance.starting_point import NoStartingPoint, StartingPoint, derive_starting_point
from app.financials.checks import check_statements, describe_record
from app.financials.facts import Filing
from app.financials.periods import build_history
from app.financials.picks import Note
from app.financials.statements import annual_statements, quarterly_statements
from app.financials.valuation_items import VALUATION_TAGS
from app.providers.base import CompanyRecord
from app.services.company_financials import (
    CompanyFinancialsService,
    no_data_message,
    why_empty,
)
from app.services.provenance import SourceReport


class DcfStatus(StrEnum):
    AVAILABLE = "available"
    NO_DATA = "no_data"  # no figures that this app can read
    NOT_SUITABLE = "not_suitable"  # figures exist, but the model doesn't fit the company


@dataclass(frozen=True, slots=True)
class CompanyDcf:
    company: CompanyRecord
    source: SourceReport
    status: DcfStatus
    message: str | None = None  # why there is no model; None when there is
    currency: str | None = None
    start: StartingPoint | None = None
    notes: tuple[Note, ...] = ()

    @property
    def filings(self) -> dict[str, Filing]:
        """The reports behind the amounts of the bridge, by accession number."""
        if self.start is None:
            return {}
        start = self.start
        items = (
            start.cash,
            start.investments,
            start.debt,
            start.preferred_stock,
            start.outside_owners,
            start.diluted_shares,
        )
        return {fact.filing.accession: fact.filing for item in items for fact in item.facts}


class CompanyDcfService:
    def __init__(
        self,
        financials: CompanyFinancialsService,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._financials = financials
        self._clock = clock

    def get(self, ticker: str) -> tuple[CompanyDcf | None, SourceReport]:
        """The starting point for a ticker, or None when the directory doesn't know it.

        The second value describes the directory that was searched. Raises a ProviderError when
        the company exists but its data can't be obtained.
        """
        found, directory_report = self._financials.documents(ticker)
        if found is None:
            return None, directory_report
        company, source = found.company, found.source
        if not found.documents:
            message = no_data_message(source)
            return CompanyDcf(company, source, DcfStatus.NO_DATA, message), directory_report

        facts = found.read(VALUATION_TAGS)
        history = build_history(facts)
        if not history.years:
            _, message = why_empty(facts, "annual", has_years=False)
            return CompanyDcf(company, source, DcfStatus.NO_DATA, message), directory_report
        annual = check_statements(annual_statements(history), history)
        quarterly = check_statements(quarterly_statements(history), history)
        try:
            start = derive_starting_point(annual, quarterly, history)
        except NoStartingPoint as exc:
            result = CompanyDcf(company, source, DcfStatus.NOT_SUITABLE, str(exc))
            return result, directory_report
        notes = describe_record(
            facts, history, since=start.history[0].end.start, today=self._clock().date()
        )
        result = CompanyDcf(
            company, source, DcfStatus.AVAILABLE, None, facts.currency, start, notes
        )
        return result, directory_report
