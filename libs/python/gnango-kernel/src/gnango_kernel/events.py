"""Domain events and aggregate roots."""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import Any, ClassVar
from uuid import UUID

from gnango_kernel.clock import utcnow
from gnango_kernel.ids import new_id
from gnango_kernel.money import Money

_BASE_FIELDS = {"shop_id", "aggregate_id", "aggregate_version", "event_id", "occurred_at"}


def to_jsonable(value: Any) -> Any:
    if isinstance(value, Money):
        return value.as_dict()
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, datetime | date):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, Enum):
        return value.value
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {f.name: to_jsonable(getattr(value, f.name)) for f in dataclasses.fields(value)}
    if isinstance(value, dict):
        return {str(k): to_jsonable(v) for k, v in value.items()}
    if isinstance(value, list | tuple | set | frozenset):
        return [to_jsonable(v) for v in value]
    return value


@dataclass(frozen=True, kw_only=True)
class DomainEvent:
    """Past-tense fact. TYPE is the RabbitMQ routing key: <context>.<aggregate>.<event>.v<major>."""

    TYPE: ClassVar[str]

    shop_id: UUID
    aggregate_id: UUID
    aggregate_version: int = 1
    event_id: UUID = field(default_factory=new_id)
    occurred_at: datetime = field(default_factory=utcnow)

    def payload(self) -> dict[str, Any]:
        return {
            f.name: to_jsonable(getattr(self, f.name))
            for f in dataclasses.fields(self)
            if f.name not in _BASE_FIELDS
        }


class AggregateRoot:
    """Collects domain events; the unit of work publishes them to the outbox on commit."""

    version: int

    def record(self, event: DomainEvent) -> None:
        self.__dict__.setdefault("_pending_events", []).append(event)

    def pull_events(self) -> list[DomainEvent]:
        events = self.__dict__.get("_pending_events", [])
        self.__dict__["_pending_events"] = []
        return list(events)

    def bump_version(self) -> int:
        self.version += 1
        return self.version
