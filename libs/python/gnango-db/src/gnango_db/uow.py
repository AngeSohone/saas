"""Units of work: collect aggregate events and write them to the outbox in the same transaction."""

from __future__ import annotations

from typing import Any, Self
from uuid import UUID

from gnango_kernel.events import AggregateRoot, DomainEvent
from gnango_messaging import inbox
from gnango_messaging.outbox import add_to_outbox
from sqlalchemy import Engine
from sqlmodel import Session


class TrackingRepository:
    """Base for repositories: remembers aggregates loaded/added so their events get published."""

    def __init__(self) -> None:
        self.seen: list[AggregateRoot] = []

    def _track(self, aggregate: Any) -> Any:
        if aggregate is not None and all(a is not aggregate for a in self.seen):
            self.seen.append(aggregate)
        return aggregate


class _EventCollector:
    _repos: list[TrackingRepository]

    def _collect(self) -> list[DomainEvent]:
        events: list[DomainEvent] = []
        for repo in self._repos:
            for aggregate in repo.seen:
                events.extend(aggregate.pull_events())
        return events


class SqlUnitOfWork(_EventCollector):
    """Subclasses implement `_repositories(session)` returning the repositories they expose."""

    def __init__(self, engine: Engine, source: str, shop_id: UUID | None = None, *, system: bool = False):
        self._engine = engine
        self._source = source
        self._shop_id = shop_id
        self._system = system
        self.session: Session
        self._repos = []

    def _repositories(self, session: Session) -> list[TrackingRepository]:
        raise NotImplementedError

    def __enter__(self) -> Self:
        from gnango_db.base import open_session

        self.session = open_session(self._engine, self._shop_id, system=self._system)
        self._repos = self._repositories(self.session)
        return self

    def __exit__(self, *exc: object) -> None:
        self.session.rollback()
        self.session.close()

    def commit(self) -> None:
        add_to_outbox(self.session, self._collect(), self._source)
        self.session.commit()

    def inbox_seen(self, message_id: str, consumer: str) -> bool:
        return inbox.seen(self.session, message_id, consumer)

    def mark_inbox(self, message_id: str, consumer: str, message_type: str) -> None:
        inbox.mark(self.session, message_id, consumer, message_type)


class InMemoryUnitOfWork(_EventCollector):
    """Fake for unit/API tests and local dev without a database."""

    def __init__(self) -> None:
        self._repos = []
        self.published: list[DomainEvent] = []
        self.commits = 0
        self._inbox: set[tuple[str, str]] = set()
        self._pending_inbox: set[tuple[str, str]] = set()

    def _repositories(self) -> list[TrackingRepository]:
        raise NotImplementedError

    def __enter__(self) -> Self:
        self._repos = self._repositories()
        for repo in self._repos:
            repo.seen.clear()
        self._pending_inbox = set()
        return self

    def __exit__(self, *exc: object) -> None:
        self._pending_inbox = set()

    def commit(self) -> None:
        self.published.extend(self._collect())
        self._inbox |= self._pending_inbox
        self.commits += 1

    def inbox_seen(self, message_id: str, consumer: str) -> bool:
        return (message_id, consumer) in self._inbox

    def mark_inbox(self, message_id: str, consumer: str, message_type: str) -> None:
        self._pending_inbox.add((message_id, consumer))

    def event_types(self) -> list[str]:
        return [e.TYPE for e in self.published]
