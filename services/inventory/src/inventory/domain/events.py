from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from gnango_kernel.events import DomainEvent
from gnango_kernel.money import Money


@dataclass(frozen=True, kw_only=True)
class StockChanged(DomainEvent):
    TYPE = "inventory.stock.changed.v1"
    variant_id: UUID
    location_id: UUID
    delta: int
    reason: str
    on_hand: int
    reserved: int
    available: int
    avg_cost: Money | None
    reference: str | None = None


@dataclass(frozen=True, kw_only=True)
class LowStockDetected(DomainEvent):
    TYPE = "inventory.stock.low.v1"
    variant_id: UUID
    location_id: UUID
    label: str
    available: int
    min_level: int


@dataclass(frozen=True, kw_only=True)
class SupplyReceived(DomainEvent):
    TYPE = "inventory.supply.received.v1"
    provider_id: UUID | None
    reference: str | None
    location_id: UUID
    complete: bool
    lines: list[dict[str, Any]] = field(default_factory=list)


@dataclass(frozen=True, kw_only=True)
class SupplyReturned(DomainEvent):
    TYPE = "inventory.supply.returned.v1"
    provider_id: UUID | None
    reason: str | None
    lines: list[dict[str, Any]] = field(default_factory=list)


@dataclass(frozen=True, kw_only=True)
class StockCounted(DomainEvent):
    TYPE = "inventory.count.validated.v1"
    location_id: UUID
    lines: int  # counted lines
    differences: list[dict[str, Any]] = field(default_factory=list)  # variant_id, delta


@dataclass(frozen=True, kw_only=True)
class StockTransferred(DomainEvent):
    TYPE = "inventory.transfer.done.v1"
    from_location_id: UUID
    to_location_id: UUID
    lines: list[dict[str, Any]] = field(default_factory=list)  # variant_id, quantity


@dataclass(frozen=True, kw_only=True)
class ReservationHeld(DomainEvent):
    """Units are held for an order (`reference`: the order id) until `expires_at`."""

    TYPE = "inventory.reservation.held.v1"
    reference: str
    expires_at: str
    lines: list[dict[str, Any]] = field(default_factory=list)  # variant_id, quantity


@dataclass(frozen=True, kw_only=True)
class ReservationExpired(DomainEvent):
    """The deadline passed unpaid: the held units are free again (a later payment must find them in stock)."""

    TYPE = "inventory.reservation.expired.v1"
    reference: str
    lines: list[dict[str, Any]] = field(default_factory=list)  # variant_id, quantity


@dataclass(frozen=True, kw_only=True)
class ReservationRefused(DomainEvent):
    """Not enough stock for an order: nothing is held."""

    TYPE = "inventory.reservation.refused.v1"
    reference: str
    shortages: list[dict[str, Any]] = field(default_factory=list)  # variant_id, requested, available
