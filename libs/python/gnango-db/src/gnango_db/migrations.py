"""Alembic helpers shared by service migrations."""

from __future__ import annotations

from pathlib import Path

import sqlalchemy as sa
from alembic import command, op
from alembic.config import Config

from gnango_db.base import rls_policy_sql


def alembic_config(script_location: Path, database_url: str) -> Config:
    cfg = Config()
    cfg.set_main_option("script_location", str(script_location))
    cfg.set_main_option("sqlalchemy.url", database_url.replace("%", "%%"))
    return cfg


def upgrade_head(script_location: Path, database_url: str) -> None:
    command.upgrade(alembic_config(script_location, database_url), "head")


def timestamps() -> list[sa.Column]:
    return [
        sa.Column("dt_created", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("dt_updated", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    ]


def create_messaging_tables() -> None:
    op.create_table(
        "outbox",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("routing_key", sa.String(200), nullable=False),
        sa.Column("envelope", sa.JSON(), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_error", sa.Text()),
        sa.Column("published_at", sa.DateTime(timezone=True)),
        *timestamps(),
    )
    op.create_index(
        "ix_outbox_unpublished", "outbox", ["dt_created"], postgresql_where=sa.text("published_at IS NULL")
    )
    op.create_table(
        "inbox",
        sa.Column("message_id", sa.String(100), primary_key=True),
        sa.Column("consumer", sa.String(100), primary_key=True),
        sa.Column("message_type", sa.String(200), nullable=False),
        *timestamps(),
    )


def enable_rls(table: str, column: str = "shop_id") -> None:
    for statement in rls_policy_sql(table, column):
        op.execute(statement)
