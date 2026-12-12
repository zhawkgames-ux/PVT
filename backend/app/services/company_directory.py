"""Company directory service: decides where company identity data comes from.

Responsibilities
* Keep a local SQLite cache of the SEC company ticker directory and refresh it when stale.
* Answer each search or lookup from exactly one source, chosen in this order
  (docs/DECISIONS.md, D8):
    1. the cached SEC directory, either fresh or stale with a visible notice;
    2. mock data (fictional, flagged), only when there is no real data at all or when mock
       mode is switched on explicitly.
* Never write mock records to the database.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import ColumnElement, delete, func, insert, select
from sqlalchemy.orm import Session, sessionmaker

from app.config import DataProviderName
from app.db.models import CachedCompany, DatasetSync
from app.providers.base import (
    CompanyDirectoryProvider,
    CompanyRecord,
    ProviderError,
    ProviderInfo,
    ProviderNotConfiguredError,
)
from app.providers.sec_edgar import SEC_EDGAR_INFO
from app.services.company_search import (
    RankedMatch,
    normalize_name,
    normalize_ticker,
    rank_companies,
)
from app.services.provenance import SourceReport

logger = logging.getLogger(__name__)

DATASET_ID = "company_directory"
_KNOWN_PROVIDERS = {SEC_EDGAR_INFO.id: SEC_EDGAR_INFO}


@dataclass(frozen=True, slots=True)
class DirectoryStatus:
    source: SourceReport
    ticker_count: int
    company_count: int  # distinct companies; one company can have several tickers
    exchange_counts: dict[str, int]
    auto_refresh_enabled: bool
    last_error: str | None


class CompanyDirectoryService:
    def __init__(
        self,
        *,
        mode: DataProviderName,
        session_factory: sessionmaker[Session],
        live_provider: CompanyDirectoryProvider | None,
        mock_provider: CompanyDirectoryProvider,
        max_age: timedelta,
        live_disabled_reason: str | None = None,
        failure_backoff: timedelta = timedelta(minutes=5),
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._mode = mode
        self._session_factory = session_factory
        self._live = live_provider if mode == "sec" else None
        self._mock = mock_provider
        self._max_age = max_age
        self._live_disabled_reason = live_disabled_reason
        self._failure_backoff = failure_backoff
        self._clock = clock
        self._refresh_lock = threading.Lock()
        self._last_failure_at: datetime | None = None
        self._last_error: str | None = None

    @property
    def max_age(self) -> timedelta:
        return self._max_age

    # ------------------------------------------------------------------ refreshing

    def refresh(self) -> int:
        """Download the directory and replace the cache in one transaction.

        Returns the number of tickers stored. If the download fails, a ProviderError is
        raised and the existing cache is left untouched.
        """
        if self._live is None:
            raise ProviderNotConfiguredError(
                self._live_disabled_reason or "Live data is switched off (DATA_PROVIDER=mock)."
            )
        records = self._live.fetch_companies()
        synced_at = self._clock().astimezone(UTC)
        with self._session_factory.begin() as session:
            session.execute(delete(CachedCompany))
            session.execute(insert(CachedCompany), [_to_row(record) for record in records])
            session.merge(
                DatasetSync(
                    dataset=DATASET_ID,
                    provider_id=self._live.info.id,
                    source_url=self._live.source_url or "",
                    synced_at=synced_at,
                    record_count=len(records),
                )
            )
        self._last_failure_at = None
        self._last_error = None
        logger.info(
            "Company directory refreshed from %s: %d tickers", self._live.info.name, len(records)
        )
        return len(records)

    def ensure_fresh(self) -> None:
        """Refresh the cache if it's missing or stale. Never raises.

        On failure the error is remembered and the last good data keeps being served. The
        next attempt waits for the back-off period, so an outage doesn't slow every request.
        """
        if self._live is None or self._is_fresh():
            return
        with self._refresh_lock:
            if self._is_fresh():  # another thread refreshed while we waited for the lock
                return
            now = self._clock()
            if self._last_failure_at and now - self._last_failure_at < self._failure_backoff:
                return
            try:
                self.refresh()
            except ProviderError as exc:
                self._record_failure(now, str(exc))
            except Exception as exc:  # e.g. a database error: keep the traceback in the log
                logger.exception("Unexpected error while refreshing the company directory")
                self._record_failure(now, f"Unexpected error: {exc}")

    # --------------------------------------------------------------------- reading

    def search(self, query: str, limit: int) -> tuple[list[RankedMatch], SourceReport]:
        self.ensure_fresh()
        if self._mode == "sec":
            with self._session_factory() as session:
                sync = session.get(DatasetSync, DATASET_ID)
                if sync is not None:
                    candidates = _candidate_records(session, query, limit)
                    return rank_companies(candidates, query, limit), self._cache_report(sync)
        return rank_companies(self._mock.fetch_companies(), query, limit), self._mock_report()

    def get_company(self, ticker: str) -> tuple[CompanyRecord | None, SourceReport]:
        self.ensure_fresh()
        if self._mode == "sec":
            with self._session_factory() as session:
                sync = session.get(DatasetSync, DATASET_ID)
                if sync is not None:
                    return _lookup_cached(session, ticker), self._cache_report(sync)
        return _lookup_mock(self._mock.fetch_companies(), ticker), self._mock_report()

    def status(self) -> DirectoryStatus:
        """Describe the active source. Reports only; never triggers a download."""
        last_error = self._last_error or self._live_disabled_reason
        if self._mode == "sec":
            with self._session_factory() as session:
                sync = session.get(DatasetSync, DATASET_ID)
                if sync is not None:
                    company_count = session.scalar(
                        select(func.count(func.distinct(CachedCompany.cik)))
                    )
                    exchange_rows = session.execute(
                        select(CachedCompany.exchange, func.count()).group_by(
                            CachedCompany.exchange
                        )
                    )
                    return DirectoryStatus(
                        source=self._cache_report(sync),
                        ticker_count=sync.record_count,
                        company_count=company_count or 0,
                        exchange_counts=_exchange_counts((ex, n) for ex, n in exchange_rows),
                        auto_refresh_enabled=self._live is not None,
                        last_error=last_error,
                    )
        records = self._mock.fetch_companies()
        return DirectoryStatus(
            source=self._mock_report(),
            ticker_count=len(records),
            company_count=len(records),
            exchange_counts=_exchange_counts((r.exchange, 1) for r in records),
            auto_refresh_enabled=self._live is not None,
            last_error=last_error,
        )

    def close(self) -> None:
        close = getattr(self._live, "close", None)
        if callable(close):
            close()

    # ------------------------------------------------------------------- internals

    def _record_failure(self, when: datetime, message: str) -> None:
        self._last_failure_at = when
        self._last_error = message
        logger.warning("Company directory refresh failed: %s", message)

    def _is_fresh(self) -> bool:
        with self._session_factory() as session:
            sync = session.get(DatasetSync, DATASET_ID)
            return sync is not None and not self._is_stale(sync)

    def _is_stale(self, sync: DatasetSync) -> bool:
        return self._clock() - _as_utc(sync.synced_at) > self._max_age

    def _cache_report(self, sync: DatasetSync) -> SourceReport:
        retrieved_at = _as_utc(sync.synced_at)
        is_stale = self._is_stale(sync)
        notice = None
        if is_stale:
            hours = f"{self._max_age.total_seconds() / 3600:g}"
            notice = (
                f"This company directory was last refreshed {retrieved_at:%Y-%m-%d %H:%M} UTC, "
                f"more than {hours} hours ago."
            )
            reason = self._last_error or self._live_disabled_reason
            if reason:
                notice += f" Refreshing is not working: {reason}"
        provider = _KNOWN_PROVIDERS.get(sync.provider_id) or ProviderInfo(
            id=sync.provider_id, name=sync.provider_id, is_mock=False
        )
        return SourceReport(
            provider=provider,
            retrieved_at=retrieved_at,
            is_stale=is_stale,
            notice=notice,
            dataset_url=sync.source_url or None,
        )

    def _mock_report(self) -> SourceReport:
        if self._mode == "mock":
            notice = "Mock mode is on (DATA_PROVIDER=mock). Every company shown is fictional."
        else:
            reason = (
                self._last_error
                or self._live_disabled_reason
                or "the SEC directory has not been downloaded yet"
            )
            notice = f"Real SEC data is unavailable ({reason}). Showing fictional demo companies."
        return SourceReport(
            provider=self._mock.info,
            retrieved_at=None,
            is_stale=False,
            notice=notice,
            dataset_url=None,
        )


# ------------------------------------------------------------------------ helpers


def _to_row(record: CompanyRecord) -> dict[str, object]:
    return {
        "ticker": record.ticker,
        "ticker_key": normalize_ticker(record.ticker),
        "name": record.name,
        "name_key": normalize_name(record.name),
        "cik": record.cik,
        "exchange": record.exchange,
        "source_rank": record.source_rank,
    }


def _to_record(row: CachedCompany) -> CompanyRecord:
    return CompanyRecord(
        ticker=row.ticker,
        name=row.name,
        cik=row.cik,
        exchange=row.exchange,
        source_rank=row.source_rank,
    )


def _candidate_records(session: Session, query: str, limit: int) -> list[CompanyRecord]:
    """Load just enough rows for ``rank_companies`` to produce the exact top ``limit``.

    For each match type we take the ``limit`` best rows by source rank. That's sufficient
    because a row in the final top ``limit`` is always in the top ``limit`` of its own match
    type, and it avoids loading the whole table. The normalized keys contain only letters,
    digits and single spaces, so the user's input can't inject LIKE wildcards.
    """
    ticker_query = normalize_ticker(query)
    name_query = normalize_name(query)
    conditions: list[ColumnElement[bool]] = []
    if ticker_query:
        conditions += [
            CachedCompany.ticker_key == ticker_query,
            CachedCompany.ticker_key.like(f"{ticker_query}%"),
        ]
    if name_query:
        conditions += [
            CachedCompany.name_key.like(f"{name_query}%"),
            CachedCompany.name_key.like(f"% {name_query}%"),
            func.replace(CachedCompany.name_key, " ", "").like(f"%{name_query.replace(' ', '')}%"),
        ]

    rows: dict[int, CachedCompany] = {}
    for condition in conditions:
        statement = (
            select(CachedCompany).where(condition).order_by(CachedCompany.source_rank).limit(limit)
        )
        for row in session.scalars(statement):
            rows[row.id] = row
    return [_to_record(row) for row in rows.values()]


def _lookup_cached(session: Session, ticker: str) -> CompanyRecord | None:
    exact = session.scalars(
        select(CachedCompany).where(CachedCompany.ticker == ticker.strip().upper())
    ).first()
    if exact is not None:
        return _to_record(exact)
    key = normalize_ticker(ticker)
    if not key:
        return None
    closest = session.scalars(
        select(CachedCompany)
        .where(CachedCompany.ticker_key == key)
        .order_by(CachedCompany.source_rank)
        .limit(1)
    ).first()
    return _to_record(closest) if closest is not None else None


def _lookup_mock(records: Iterable[CompanyRecord], ticker: str) -> CompanyRecord | None:
    key = normalize_ticker(ticker)
    if not key:
        return None
    return next((r for r in records if normalize_ticker(r.ticker) == key), None)


def _exchange_counts(pairs: Iterable[tuple[str | None, int]]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for exchange, count in pairs:
        label = exchange or "Not specified"
        counts[label] = counts.get(label, 0) + count
    return dict(sorted(counts.items(), key=lambda item: (-item[1], item[0])))


def _as_utc(value: datetime) -> datetime:
    """SQLite drops timezone info when storing; every timestamp we store is UTC."""
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)
