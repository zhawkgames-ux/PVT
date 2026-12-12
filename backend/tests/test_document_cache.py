"""Document cache: freshness, outages, "nothing there", and concurrent requests."""

from __future__ import annotations

import threading
from collections.abc import Callable
from datetime import timedelta

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker

from app.db.models import CachedDocument
from app.providers.base import ProviderNotFoundError, ProviderUnavailableError
from app.services.document_cache import DocumentCache, DocumentId
from tests.fakes import FakeClock

APPLE = DocumentId("sec_edgar", "company_facts", "0000320193")
URL = "https://example.test/facts.json"


class Source:
    """Stands in for a download: returns ``content`` or raises ``error``, and counts calls."""

    def __init__(self, content: bytes = b"v1", error: Exception | None = None) -> None:
        self.content, self.error, self.calls = content, error, 0

    def __call__(self) -> bytes:
        self.calls += 1
        if self.error is not None:
            raise self.error
        return self.content


@pytest.fixture
def make_cache(
    session_factory: sessionmaker[Session], clock: FakeClock
) -> Callable[..., DocumentCache]:
    def _make(max_documents: int = 100) -> DocumentCache:
        return DocumentCache(
            session_factory,
            max_age=timedelta(hours=24),
            max_documents=max_documents,
            clock=clock,
        )

    return _make


def test_downloads_once_and_then_reuses_the_copy(
    make_cache: Callable[..., DocumentCache], clock: FakeClock
) -> None:
    source = Source()
    first = make_cache().get(APPLE, URL, source)
    clock.advance(hours=23)
    second = make_cache().get(APPLE, URL, source)  # a new cache object, as after a restart
    assert source.calls == 1
    assert first.content == second.content == b"v1"
    assert second.retrieved_at == first.retrieved_at
    assert not second.is_stale


def test_old_copy_is_downloaded_again(
    make_cache: Callable[..., DocumentCache], clock: FakeClock
) -> None:
    cache, source = make_cache(), Source()
    cache.get(APPLE, URL, source)
    clock.advance(hours=25)
    source.content = b"v2"
    document = cache.get(APPLE, URL, source)
    assert (document.content, document.is_stale, source.calls) == (b"v2", False, 2)


def test_outage_serves_the_old_copy_and_says_so(
    make_cache: Callable[..., DocumentCache], clock: FakeClock
) -> None:
    cache, source = make_cache(), Source()
    downloaded_at = cache.get(APPLE, URL, source).retrieved_at
    clock.advance(hours=25)
    source.error = ProviderUnavailableError("SEC is down")
    document = cache.get(APPLE, URL, source)
    assert document.content == b"v1"
    assert document.is_stale
    assert document.refresh_error == "SEC is down"
    assert document.retrieved_at == downloaded_at


def test_outage_without_a_copy_raises(make_cache: Callable[..., DocumentCache]) -> None:
    with pytest.raises(ProviderUnavailableError, match="SEC is down"):
        make_cache().get(APPLE, URL, Source(error=ProviderUnavailableError("SEC is down")))


def test_source_is_left_alone_after_a_failure(
    make_cache: Callable[..., DocumentCache], clock: FakeClock
) -> None:
    cache, source = make_cache(), Source(error=ProviderUnavailableError("SEC is down"))
    for _ in range(3):
        with pytest.raises(ProviderUnavailableError, match="SEC is down"):
            cache.get(APPLE, URL, source)
    assert source.calls == 1
    clock.advance(minutes=6)
    source.error = None
    assert cache.get(APPLE, URL, source).content == b"v1"


def test_nothing_at_the_source_is_remembered(make_cache: Callable[..., DocumentCache]) -> None:
    cache, source = make_cache(), Source(error=ProviderNotFoundError("404"))
    assert cache.get(APPLE, URL, source).content is None
    assert cache.get(APPLE, URL, source).content is None
    assert source.calls == 1


def test_a_document_that_vanishes_from_the_source_is_kept(
    make_cache: Callable[..., DocumentCache], clock: FakeClock
) -> None:
    cache, source = make_cache(), Source()
    cache.get(APPLE, URL, source)
    clock.advance(hours=25)
    source.error = ProviderNotFoundError("404")
    document = cache.get(APPLE, URL, source)
    assert (document.content, document.is_stale) == (b"v1", True)


def test_oldest_documents_are_dropped_beyond_the_limit(
    make_cache: Callable[..., DocumentCache],
    session_factory: sessionmaker[Session],
    clock: FakeClock,
) -> None:
    cache = make_cache(max_documents=2)
    for key in ("1", "2", "3"):
        cache.get(DocumentId("sec_edgar", "company_facts", key), URL, Source())
        clock.advance(minutes=1)
    with session_factory() as session:
        keys = session.scalars(select(CachedDocument.document_key)).all()
    assert sorted(keys) == ["2", "3"]


def test_failing_to_store_does_not_lose_the_download(
    make_cache: Callable[..., DocumentCache], monkeypatch: pytest.MonkeyPatch
) -> None:
    cache = make_cache()

    def disk_full(*args: object) -> None:
        raise OperationalError("insert", {}, Exception("disk full"))

    monkeypatch.setattr(cache, "_drop_oldest", disk_full)
    assert cache.get(APPLE, URL, Source()).content == b"v1"


def test_simultaneous_requests_share_one_download(
    make_cache: Callable[..., DocumentCache], session_factory: sessionmaker[Session]
) -> None:
    cache, started, release = make_cache(), threading.Event(), threading.Event()
    calls: list[int] = []

    def slow_download() -> bytes:
        calls.append(1)
        started.set()
        release.wait(timeout=5)
        return b"v1"

    results: list[bytes | None] = []
    threads = [
        threading.Thread(
            target=lambda: results.append(cache.get(APPLE, URL, slow_download).content)
        )
        for _ in range(5)
    ]
    threads[0].start()
    started.wait(timeout=5)
    for thread in threads[1:]:
        thread.start()
    release.set()
    for thread in threads:
        thread.join(timeout=5)
    assert results == [b"v1"] * 5
    assert len(calls) == 1
    with session_factory() as session:
        assert session.scalar(select(func.count()).select_from(CachedDocument)) == 1
