"""Tables of Phases 1 to 6

Revision ID: 0001
Revises:
Created: 2026-12-15
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "cached_documents",
        sa.Column("provider_id", sa.String(length=32), nullable=False),
        sa.Column("dataset", sa.String(length=64), nullable=False),
        sa.Column("document_key", sa.String(length=64), nullable=False),
        sa.Column("url", sa.String(length=512), nullable=False),
        sa.Column("retrieved_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("content", sa.LargeBinary(), nullable=True),
        sa.PrimaryKeyConstraint("provider_id", "dataset", "document_key"),
    )
    with op.batch_alter_table("cached_documents", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_cached_documents_retrieved_at"), ["retrieved_at"], unique=False
        )

    op.create_table(
        "companies",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("ticker", sa.String(length=20), nullable=False),
        sa.Column("ticker_key", sa.String(length=20), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("name_key", sa.String(length=255), nullable=False),
        sa.Column("cik", sa.String(length=10), nullable=False),
        sa.Column("exchange", sa.String(length=32), nullable=True),
        sa.Column("source_rank", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("ticker"),
    )
    with op.batch_alter_table("companies", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_companies_cik"), ["cik"], unique=False)
        batch_op.create_index(batch_op.f("ix_companies_source_rank"), ["source_rank"], unique=False)
        batch_op.create_index(batch_op.f("ix_companies_ticker_key"), ["ticker_key"], unique=False)

    op.create_table(
        "dataset_syncs",
        sa.Column("dataset", sa.String(length=64), nullable=False),
        sa.Column("provider_id", sa.String(length=32), nullable=False),
        sa.Column("source_url", sa.String(length=512), nullable=False),
        sa.Column("synced_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("record_count", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("dataset"),
    )
    op.create_table(
        "research_answers",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("company_key", sa.String(length=32), nullable=False),
        sa.Column("asked_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("content", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    with op.batch_alter_table("research_answers", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_research_answers_asked_at"), ["asked_at"], unique=False
        )
        batch_op.create_index(
            batch_op.f("ix_research_answers_company_key"), ["company_key"], unique=False
        )

    op.create_table(
        "saved_models",
        sa.Column("company_key", sa.String(length=32), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("saved_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("company_key", "kind"),
    )


def downgrade() -> None:
    op.drop_table("saved_models")
    with op.batch_alter_table("research_answers", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_research_answers_company_key"))
        batch_op.drop_index(batch_op.f("ix_research_answers_asked_at"))

    op.drop_table("research_answers")
    op.drop_table("dataset_syncs")
    with op.batch_alter_table("companies", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_companies_ticker_key"))
        batch_op.drop_index(batch_op.f("ix_companies_source_rank"))
        batch_op.drop_index(batch_op.f("ix_companies_cik"))

    op.drop_table("companies")
    with op.batch_alter_table("cached_documents", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_cached_documents_retrieved_at"))

    op.drop_table("cached_documents")
