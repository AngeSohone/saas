"""Engine, tenant-scoped sessions (PostgreSQL RLS) and the timestamp mixin."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from gnango_kernel.clock import utcnow
from sqlalchemy import DateTime, Engine, event, text
from sqlalchemy.orm import SessionTransaction
from sqlmodel import Field, Session, SQLModel, create_engine


class Timestamped(SQLModel):
    """Every table carries dt_created and dt_updated (timezone-aware)."""

    dt_created: datetime = Field(default_factory=utcnow, sa_type=DateTime(timezone=True), nullable=False)
    dt_updated: datetime = Field(
        default_factory=utcnow,
        sa_type=DateTime(timezone=True),
        nullable=False,
        sa_column_kwargs={"onupdate": utcnow},
    )


def make_engine(url: str, **kwargs: Any) -> Engine:
    """PostgreSQL only: tenant isolation (RLS), full-text search and generated columns depend on it."""
    engine = create_engine(url, pool_pre_ping=True, **kwargs)
    if engine.dialect.name != "postgresql":
        raise ValueError(f"Gnango services need PostgreSQL, got {engine.dialect.name!r}")
    return engine


def open_session(engine: Engine, shop_id: UUID | None = None, *, system: bool = False) -> Session:
    """Open a session whose every transaction is scoped to `shop_id` by RLS.

    `system=True` (outbox relay, cross-shop lookups such as "my shops") sets app.bypass_rls.
    Without either, RLS policies return no tenant rows (fail closed).
    """
    session = Session(engine, expire_on_commit=False)

    @event.listens_for(session, "after_begin")
    def _scope(_session: Session, _tx: SessionTransaction, connection: Any) -> None:
        if shop_id is not None:
            connection.execute(text("SELECT set_config('app.shop_id', :sid, true)"), {"sid": str(shop_id)})
        if system:
            connection.execute(text("SELECT set_config('app.bypass_rls', 'on', true)"))

    return session


def rls_policy_sql(table: str, column: str = "shop_id") -> list[str]:
    """SQL enabling forced RLS on a tenant table (used by service migrations).

    FORCE makes the policy apply to the table owner too; the application must not connect as a
    superuser (superusers always bypass RLS).
    """
    predicate = (
        "current_setting('app.bypass_rls', true) = 'on' "
        f"OR {column} = nullif(current_setting('app.shop_id', true), '')::uuid"
    )
    return [
        f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY",
        f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY",
        f"CREATE POLICY tenant_isolation ON {table} USING ({predicate}) WITH CHECK ({predicate})",
    ]
