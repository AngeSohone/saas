from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from gnango_kernel.events import DomainEvent
from gnango_kernel.money import Money


@dataclass(frozen=True, kw_only=True)
class OrderPlaced(DomainEvent):
    """An online order waits for its stock: inventory holds the units until `expires_at` (or refuses)."""

    TYPE = "sales.order.placed.v1"
    number: str
    channel: str
    expires_at: str
    lines: list[dict[str, Any]] = field(default_factory=list)  # variant_id, quantity


@dataclass(frozen=True, kw_only=True)
class OrderPaid(DomainEvent):
    """The order is paid: its units leave the stock (inventory), whatever happened to the hold."""

    TYPE = "sales.order.paid.v1"
    number: str
    channel: str
    customer_id: UUID
    total: Money
    lines: list[dict[str, Any]] = field(default_factory=list)  # variant_id, quantity


@dataclass(frozen=True, kw_only=True)
class OrderOutOfStock(DomainEvent):
    """Paid after its hold ended, but the units were gone: no sale, the owner refunds the customer."""

    TYPE = "sales.order.out-of-stock.v1"
    number: str
    customer_id: UUID
    total: Money
    shortages: list[dict[str, Any]] = field(default_factory=list)  # variant_id, requested, available


@dataclass(frozen=True, kw_only=True)
class OrderShipped(DomainEvent):
    """The shop handed the order to a carrier and gave its tracking code: the customer is told by email."""

    TYPE = "sales.order.shipped.v1"
    number: str
    carrier: str
    tracking_code: str
    tracking_url: str | None = None


@dataclass(frozen=True, kw_only=True)
class OrderCancelled(DomainEvent):
    """Cancelled or not paid in time: held units are available again."""

    TYPE = "sales.order.cancelled.v1"
    number: str
    reason: str
    lines: list[dict[str, Any]] = field(default_factory=list)


@dataclass(frozen=True, kw_only=True)
class PaymentConfirmed(DomainEvent):
    TYPE = "sales.payment.confirmed.v1"
    order_id: UUID
    method: str
    amount: Money


@dataclass(frozen=True, kw_only=True)
class SaleCompleted(DomainEvent):
    """A paid sale and its receipt (analytics, notifications, customer stats)."""

    TYPE = "sales.sale.completed.v1"
    order_id: UUID
    receipt_number: str
    channel: str
    customer_id: UUID
    campaign_id: UUID | None
    payment_method: str
    total: Money
    lines: list[dict[str, Any]] = field(default_factory=list)  # variant_id, product_id, quantity, unit_price


@dataclass(frozen=True, kw_only=True)
class CustomerChanged(DomainEvent):
    """Created or updated in the customer book (marketing: segments, consented messages)."""

    TYPE = "sales.customer.changed.v1"
    phone: str
    name: str
    socials: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True, kw_only=True)
class OrderHoldExtended(DomainEvent):
    """The customer chose to pay by transfer: inventory keeps the units until the new deadline."""

    TYPE = "sales.order.hold-extended.v1"
    expires_at: str
