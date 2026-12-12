"""Outbox and inbox tables, created by each service's migrations (not tenant-scoped: no RLS)."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from gnango_kernel.clock import utcnow
from sqlalchemy import JSON, DateTime, Index
from sqlmodel import Field, SQLModel


class OutboxMessage(SQLModel, table=True):
    __tablename__ = "outbox"
    __table_args__ = (Index("ix_outbox_unpublished", "dt_created", postgresql_where="published_at IS NULL"),)

    id: UUID = Field(primary_key=True)
    routing_key: str = Field(max_length=200)
    envelope: dict[str, Any] = Field(sa_type=JSON)
    attempts: int = 0
    last_error: str | None = None
    published_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))
    dt_created: datetime = Field(default_factory=utcnow, sa_type=DateTime(timezone=True))
    dt_updated: datetime = Field(
        default_factory=utcnow, sa_type=DateTime(timezone=True), sa_column_kwargs={"onupdate": utcnow}
    )


class InboxMessage(SQLModel, table=True):
    """Messages already handled by a consumer (deduplication for at-least-once delivery)."""

    __tablename__ = "inbox"

    message_id: str = Field(primary_key=True, max_length=100)
    consumer: str = Field(primary_key=True, max_length=100)
    message_type: str = Field(max_length=200)
    dt_created: datetime = Field(default_factory=utcnow, sa_type=DateTime(timezone=True))
    dt_updated: datetime = Field(
        default_factory=utcnow, sa_type=DateTime(timezone=True), sa_column_kwargs={"onupdate": utcnow}
    )
