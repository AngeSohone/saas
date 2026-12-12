"""Transactional outbox: events are stored with the aggregate, then relayed to RabbitMQ."""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import Iterable
from uuid import UUID

from gnango_kernel.clock import utcnow
from gnango_kernel.events import DomainEvent
from sqlalchemy import Engine
from sqlmodel import Session, col, select

from gnango_messaging.envelope import to_cloudevent
from gnango_messaging.ports import EventPublisher
from gnango_messaging.tables import OutboxMessage

log = logging.getLogger(__name__)


def add_to_outbox(session: Session, events: Iterable[DomainEvent], source: str) -> list[OutboxMessage]:
    rows = []
    for event in events:
        envelope = to_cloudevent(event, source)
        row = OutboxMessage(id=UUID(envelope["id"]), routing_key=event.TYPE, envelope=envelope)
        session.add(row)
        rows.append(row)
    return rows


class OutboxRelay:
    """Publishes unpublished outbox rows in creation order.

    Several relay replicas can run: rows are claimed with FOR UPDATE SKIP LOCKED.
    A row is marked published only after the broker confirmed it (at-least-once).
    """

    def __init__(self, engine: Engine, publisher: EventPublisher, batch_size: int = 100) -> None:
        self._engine = engine
        self._publisher = publisher
        self._batch_size = batch_size

    async def run_once(self) -> int:
        published = 0
        with Session(self._engine) as session:
            stmt = (
                select(OutboxMessage)
                .where(col(OutboxMessage.published_at).is_(None))
                .order_by(col(OutboxMessage.dt_created), col(OutboxMessage.id))
                .limit(self._batch_size)
            )
            if self._engine.dialect.name == "postgresql":
                stmt = stmt.with_for_update(skip_locked=True)
            rows = session.exec(stmt).all()
            for row in rows:
                try:
                    await self._publisher.publish(row.envelope)
                except Exception as exc:  # broker down: retry on next run, keep order
                    row.attempts += 1
                    row.last_error = str(exc)[:500]
                    log.warning("outbox publish failed", extra={"routing_key": row.routing_key})
                    break
                row.published_at = utcnow()
                published += 1
            session.commit()
        return published

    async def run_forever(self, idle_seconds: float = 0.5, stop: asyncio.Event | None = None) -> None:
        stop = stop or asyncio.Event()
        while not stop.is_set():
            count = await self.run_once()
            if count == 0:
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(stop.wait(), timeout=idle_seconds)
