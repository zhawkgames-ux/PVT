"""How Alembic connects. The app passes its own connection; the command line uses DATABASE_URL."""

from __future__ import annotations

from alembic import context

from app.db.models import Base


def run(connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=Base.metadata,
        render_as_batch=True,  # SQLite can't change a column in place; this copies the table
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


connection = context.config.attributes.get("connection")
if connection is not None:
    run(connection)
else:
    from app.config import get_settings
    from app.db.session import create_db_engine

    with create_db_engine(get_settings().database_url).connect() as connection:
        run(connection)
