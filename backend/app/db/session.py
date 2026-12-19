"""Database engine and session setup."""

from __future__ import annotations

from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, create_engine, inspect, make_url
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

MIGRATIONS = Path(__file__).resolve().parent / "migrations"
FIRST_STEP = "0001"  # the tables as they were before migrations


def create_db_engine(database_url: str) -> Engine:
    url = make_url(database_url)
    if url.drivername in ("postgres", "postgresql"):
        # Hosts hand out plain "postgresql://" addresses; this app's driver is psycopg 3.
        url = url.set(drivername="postgresql+psycopg")
    if url.get_backend_name() != "sqlite":
        return create_engine(url, pool_pre_ping=True)

    # FastAPI serves requests on several threads, but SQLite connections are tied to the
    # thread that created them unless we opt out.
    connect_args = {"check_same_thread": False}
    if url.database in (None, "", ":memory:"):
        # In-memory database: all threads must share one connection, otherwise each would see
        # its own empty database. Only for short checks; threads must not use it at the same time.
        return create_engine(url, connect_args=connect_args, poolclass=StaticPool)

    Path(url.database).parent.mkdir(parents=True, exist_ok=True)
    return create_engine(url, connect_args=connect_args)


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, expire_on_commit=False)


def init_db(engine: Engine) -> None:
    """Bring the tables up to date, step by step (app/db/migrations/versions).

    A database made before Phase 7 has the tables but no record of the steps. Its tables match
    the first step, so it is marked as having taken that step, and nothing is lost.
    """
    config = Config()
    config.set_main_option("script_location", str(MIGRATIONS))
    with engine.begin() as connection:
        config.attributes["connection"] = connection
        tables = inspect(connection).get_table_names()
        if "companies" in tables and "alembic_version" not in tables:
            command.stamp(config, FIRST_STEP)
        command.upgrade(config, "head")
