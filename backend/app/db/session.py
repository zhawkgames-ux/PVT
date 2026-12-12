"""Database engine and session setup."""

from __future__ import annotations

from pathlib import Path

from sqlalchemy import Engine, create_engine, make_url
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.models import Base


def create_db_engine(database_url: str) -> Engine:
    url = make_url(database_url)
    if url.get_backend_name() != "sqlite":
        return create_engine(url, pool_pre_ping=True)

    # FastAPI serves requests on several threads, but SQLite connections are tied to the
    # thread that created them unless we opt out.
    connect_args = {"check_same_thread": False}
    if url.database in (None, "", ":memory:"):
        # In-memory database (tests): all threads must share one connection, otherwise
        # each would see its own empty database.
        return create_engine(url, connect_args=connect_args, poolclass=StaticPool)

    Path(url.database).parent.mkdir(parents=True, exist_ok=True)
    return create_engine(url, connect_args=connect_args)


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, expire_on_commit=False)


def init_db(engine: Engine) -> None:
    """Create any missing tables.

    Enough while tables are only added. What the user saves is one JSON text per row, so it can
    grow without changing a table. Alembic migrations take over once a table changes shape.
    """
    Base.metadata.create_all(engine)
