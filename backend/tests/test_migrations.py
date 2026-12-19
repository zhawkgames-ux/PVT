"""The migration steps build the same tables as the models, and old databases keep their data."""

from __future__ import annotations

import os
from datetime import UTC, datetime

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import inspect, select

from app.db.models import Base, SavedModel
from app.db.session import create_db_engine, create_session_factory, init_db


def urls() -> list[str]:
    """SQLite always; PostgreSQL when TEST_DATABASE_URL names an empty database (CI does)."""
    return ["sqlite://", *filter(None, [os.environ.get("TEST_DATABASE_URL")])]


@pytest.mark.parametrize("url", urls())
def test_the_steps_match_the_models(url: str) -> None:
    engine = create_db_engine(url)
    try:
        init_db(engine)
        init_db(engine)  # a second start changes nothing
        with engine.connect() as connection:
            differences = compare_metadata(MigrationContext.configure(connection), Base.metadata)
        assert differences == []
    finally:
        with engine.begin() as connection:  # leave the shared database empty for the next run
            Base.metadata.drop_all(connection)
            connection.exec_driver_sql("DROP TABLE IF EXISTS alembic_version")
        engine.dispose()


def test_a_database_from_before_migrations_keeps_its_entries(tmp_path) -> None:
    engine = create_db_engine(f"sqlite:///{tmp_path / 'old.db'}")
    Base.metadata.create_all(engine)  # how the app made its tables until Phase 7
    sessions = create_session_factory(engine)
    with sessions.begin() as session:
        saved_at = datetime(2026, 12, 12, tzinfo=UTC)
        session.add(SavedModel(company_key="AAPL", kind="dcf", content="{}", saved_at=saved_at))

    init_db(engine)

    assert "alembic_version" in inspect(engine).get_table_names()
    with sessions() as session:
        assert session.scalars(select(SavedModel.company_key)).all() == ["AAPL"]


def test_plain_postgresql_addresses_use_the_installed_driver() -> None:
    for address in (
        "postgres://u:p@db.example/app",
        "postgresql://u:p@db.example/app?sslmode=require",
    ):
        engine = create_db_engine(address)
        assert engine.url.drivername == "postgresql+psycopg"
        assert engine.url.query == ({"sslmode": "require"} if "ssl" in address else {})
