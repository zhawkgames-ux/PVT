"""Database tables (SQLAlchemy ORM models).

Downloads from external sources, which can be fetched again, and what the user saves, which
can't. Mock data is never stored (docs/ARCHITECTURE.md, section 4).
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import DateTime, Dialect, Integer, LargeBinary, String, Text, TypeDecorator
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class UtcDateTime(TypeDecorator[datetime]):
    """A moment in time, always returned in UTC.

    SQLite keeps no time zone, and PostgreSQL returns its server's own. Both become UTC here, so
    no other code has to know which database it runs on.
    """

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        if value is not None and value.tzinfo is None:
            raise ValueError("A time without a time zone can't be stored.")
        return value.astimezone(UTC) if value is not None else None

    def process_result_value(self, value: Any, dialect: Dialect) -> datetime | None:
        if value is None:
            return None
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


class Base(DeclarativeBase):
    """Parent class of every table."""


class CachedCompany(Base):
    """One row of the SEC company ticker directory: identity data only, no financials."""

    __tablename__ = "companies"

    id: Mapped[int] = mapped_column(primary_key=True)
    ticker: Mapped[str] = mapped_column(String(20), unique=True)
    ticker_key: Mapped[str] = mapped_column(String(20), index=True)  # "BRK-B" -> "BRKB"
    name: Mapped[str] = mapped_column(String(255))
    name_key: Mapped[str] = mapped_column(String(255))  # "Coca-Cola Co" -> "coca cola co"
    cik: Mapped[str] = mapped_column(String(10), index=True)  # zero-padded, "0000320193"
    exchange: Mapped[str | None] = mapped_column(String(32))
    source_rank: Mapped[int] = mapped_column(Integer, index=True)  # row order in the source


class DatasetSync(Base):
    """When a cached dataset was last downloaded, from which provider and URL."""

    __tablename__ = "dataset_syncs"

    dataset: Mapped[str] = mapped_column(String(64), primary_key=True)
    provider_id: Mapped[str] = mapped_column(String(32))
    source_url: Mapped[str] = mapped_column(String(512))
    synced_at: Mapped[datetime] = mapped_column(UtcDateTime)  # always UTC
    record_count: Mapped[int] = mapped_column(Integer)


class CachedDocument(Base):
    """A document downloaded from a source, kept exactly as received (compressed).

    Figures are worked out from it on every read, so improving the mapping rules never needs a
    new download, and any number can be traced back to what the source sent.
    """

    __tablename__ = "cached_documents"

    provider_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    dataset: Mapped[str] = mapped_column(String(64), primary_key=True)  # "company_facts"
    document_key: Mapped[str] = mapped_column(String(64), primary_key=True)  # e.g. a CIK
    url: Mapped[str] = mapped_column(String(512))
    retrieved_at: Mapped[datetime] = mapped_column(UtcDateTime, index=True)  # UTC
    content: Mapped[bytes | None] = mapped_column(LargeBinary)  # None: the source has none


class SavedModel(Base):
    """What the user entered for one company: a DCF, a set of peers, or scenarios."""

    __tablename__ = "saved_models"

    company_key: Mapped[str] = mapped_column(String(32), primary_key=True)  # the ticker
    kind: Mapped[str] = mapped_column(String(16), primary_key=True)  # "dcf"
    content: Mapped[str] = mapped_column(Text)  # JSON, see app/services/saved_models.py
    saved_at: Mapped[datetime] = mapped_column(UtcDateTime)  # UTC


class ResearchAnswer(Base):
    """One question to the assistant. Rows also count against the daily limit."""

    __tablename__ = "research_answers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    company_key: Mapped[str] = mapped_column(String(32), index=True)  # like in saved_models
    asked_at: Mapped[datetime] = mapped_column(UtcDateTime, index=True)  # UTC
    content: Mapped[str | None] = mapped_column(Text)  # JSON; None when there was no usable answer
