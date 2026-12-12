"""A cache of documents downloaded from external sources, stored in the database.

Rules
* A copy younger than ``max_age`` is served without contacting the source.
* An older copy is downloaded again. If that fails, the old copy is served and marked stale, so
  an outage never takes away data we already have.
* With no copy at all, the source's error is raised. Nothing is invented to fill the gap.
* After a failure the source is left alone for ``failure_backoff``, so a broken source doesn't
  slow down every request.
* "The source has nothing for this key" is remembered too, with empty content.
"""

from __future__ import annotations

import gzip
import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app.db.models import CachedDocument
from app.providers.base import ProviderError, ProviderNotFoundError

logger = logging.getLogger(__name__)

_LOCK_COUNT = 64


@dataclass(frozen=True, slots=True)
class DocumentId:
    provider_id: str  # "sec_edgar"
    dataset: str  # "company_facts"
    key: str  # "0000320193"


@dataclass(frozen=True, slots=True)
class Document:
    content: bytes | None  # None when the source has no document for this id
    retrieved_at: datetime
    is_stale: bool
    refresh_error: str | None  # why a stale copy could not be replaced


class DocumentCache:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        *,
        max_age: timedelta,
        max_documents: int,
        failure_backoff: timedelta = timedelta(minutes=5),
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._session_factory = session_factory
        self._max_age = max_age
        self._max_documents = max_documents
        self._failure_backoff = failure_backoff
        self._clock = clock
        # Two requests for the same company must not download it twice. One lock per document
        # would grow forever, so documents share a fixed set of locks.
        self._locks = [threading.Lock() for _ in range(_LOCK_COUNT)]
        self._failures: dict[DocumentId, tuple[datetime, ProviderError]] = {}

    @property
    def max_age(self) -> timedelta:
        return self._max_age

    def get(self, doc_id: DocumentId, url: str, fetch: Callable[[], bytes]) -> Document:
        """Return the document, calling ``fetch`` only when there is no fresh copy.

        Raises the ProviderError from ``fetch`` when there is no copy to fall back on.
        """
        stored = self._load(doc_id)
        if stored is not None and not stored.is_stale:
            return stored
        with self._locks[hash(doc_id) % _LOCK_COUNT]:
            stored = self._load(doc_id)  # another request may have refreshed it meanwhile
            if stored is not None and not stored.is_stale:
                return stored
            error = self._recent_failure(doc_id)
            if error is None:
                try:
                    return self._download(doc_id, url, fetch, has_copy=_has_content(stored))
                except ProviderError as exc:
                    self._remember_failure(doc_id, exc)
                    error = exc
            if stored is None:
                raise error
            return Document(stored.content, stored.retrieved_at, True, str(error))

    # ------------------------------------------------------------------- internals

    def _download(
        self, doc_id: DocumentId, url: str, fetch: Callable[[], bytes], *, has_copy: bool
    ) -> Document:
        content: bytes | None
        try:
            content = fetch()
        except ProviderNotFoundError:
            if has_copy:  # data doesn't disappear from a filing: keep what we have
                raise
            content = None
        document = Document(content, self._clock().astimezone(UTC), False, None)
        self._failures.pop(doc_id, None)
        self._store(doc_id, url, document)
        return document

    def _load(self, doc_id: DocumentId) -> Document | None:
        with self._session_factory() as session:
            row = session.get(CachedDocument, (doc_id.provider_id, doc_id.dataset, doc_id.key))
            if row is None:
                return None
            # SQLite drops the timezone when storing; every timestamp we store is UTC.
            retrieved_at = row.retrieved_at.replace(tzinfo=UTC)
            content = gzip.decompress(row.content) if row.content is not None else None
        return Document(
            content=content,
            retrieved_at=retrieved_at,
            is_stale=self._clock() - retrieved_at > self._max_age,
            refresh_error=None,
        )

    def _store(self, doc_id: DocumentId, url: str, document: Document) -> None:
        compressed = gzip.compress(document.content) if document.content is not None else None
        try:
            with self._session_factory.begin() as session:
                session.merge(
                    CachedDocument(
                        provider_id=doc_id.provider_id,
                        dataset=doc_id.dataset,
                        document_key=doc_id.key,
                        url=url,
                        retrieved_at=document.retrieved_at,
                        content=compressed,
                    )
                )
                session.flush()
                self._drop_oldest(session, doc_id.dataset)
        except SQLAlchemyError:
            # The cache only saves time. A full disk must not lose what we just downloaded.
            logger.exception("Could not cache %s", doc_id)

    def _drop_oldest(self, session: Session, dataset: str) -> None:
        surplus = session.scalars(
            select(CachedDocument.document_key)
            .where(CachedDocument.dataset == dataset)
            .order_by(CachedDocument.retrieved_at.desc())
            .offset(self._max_documents)
        ).all()
        if surplus:
            session.execute(
                delete(CachedDocument).where(
                    CachedDocument.dataset == dataset, CachedDocument.document_key.in_(surplus)
                )
            )

    def _recent_failure(self, doc_id: DocumentId) -> ProviderError | None:
        failure = self._failures.get(doc_id)
        if failure is None or self._clock() - failure[0] >= self._failure_backoff:
            return None
        return type(failure[1])(str(failure[1]))  # a fresh copy, without the old traceback

    def _remember_failure(self, doc_id: DocumentId, error: ProviderError) -> None:
        now = self._clock()
        logger.warning("Could not download %s: %s", doc_id, error)
        for old_id, (when, _) in list(self._failures.items()):
            if now - when >= self._failure_backoff:
                self._failures.pop(old_id, None)
        self._failures[doc_id] = (now, error)


def _has_content(document: Document | None) -> bool:
    return document is not None and document.content is not None
