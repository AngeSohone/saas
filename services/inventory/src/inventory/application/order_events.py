"""Orders from sales-service move the stock (docs/domain/context-map.md):

- `sales.order.placed.v1`: hold the units until the payment deadline, or refuse the whole order
  (`inventory.reservation.held.v1` / `inventory.reservation.refused.v1` answer sales-service);
- `sales.order.paid.v1`: the units leave the stock as a sale. A paid order is never refused: if its hold
  expired meanwhile (or it had none, e.g. a sale in the shop), the sale is recorded anyway and the stock may
  go negative, for the owner to check;
- `sales.order.hold-extended.v1`: the units wait longer (a transfer takes time);
- `sales.order.cancelled.v1`: the held units are available again.

The order id is the reservation's reference, so a replayed message finds the same reservation.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from gnango_kernel.clock import Clock

from inventory.application.ports import InventoryUnitOfWork, UowFactory
from inventory.application.use_cases import _location, _stock_item
from inventory.domain.model import MovementReason
from inventory.domain.operations import Reservation, ReservationLine, ReservationStatus, Shortage

CONSUMER = "inventory"
MIN_HOLD = timedelta(minutes=1)


def _lines(data: dict[str, Any]) -> list[tuple[UUID, int]]:
    merged: dict[UUID, int] = {}
    for line in data.get("lines") or []:
        variant_id = UUID(line["variant_id"])
        merged[variant_id] = merged.get(variant_id, 0) + int(line["quantity"])
    return list(merged.items())


def _order_reference(data: dict[str, Any]) -> str:
    return f"order:{data.get('number') or ''}".rstrip(":")[:100]


class _OrderHandler:
    uow: UowFactory

    def handle(self, envelope: dict[str, Any], apply: Any) -> None:
        shop_id, order_id = UUID(envelope["shopid"]), envelope["subject"]
        with self.uow(shop_id) as uow:
            if uow.inbox_seen(envelope["id"], CONSUMER):
                return
            apply(uow, shop_id, order_id, envelope["data"])
            uow.mark_inbox(envelope["id"], CONSUMER, envelope["type"])
            uow.commit()


@dataclass(frozen=True)
class OnOrderPlaced(_OrderHandler):
    uow: UowFactory
    clock: Clock

    def __call__(self, envelope: dict[str, Any]) -> None:
        self.handle(envelope, self._apply)

    def _apply(self, uow: InventoryUnitOfWork, shop_id: UUID, order_id: str, data: dict[str, Any]) -> None:
        if uow.reservations.by_reference(order_id) is not None:
            return  # already answered
        now = self.clock.now()
        location = _location(uow, shop_id, None)
        lines = [ReservationLine(v, location.id, q) for v, q in _lines(data)]
        items, shortages = [], []
        for line in lines:
            item = uow.stock.get(line.variant_id, line.location_id, for_update=True)
            available = item.available if item else 0
            if item is None or line.quantity > available:
                shortages.append(Shortage(line.variant_id, line.quantity, max(available, 0)))
            else:
                items.append((item, line.quantity))
        if shortages or not lines:
            uow.reservations.add(
                Reservation.refuse(
                    shop_id=shop_id, reference=order_id, lines=lines, now=now, shortages=shortages
                )
            )
            return
        deadline = datetime.fromisoformat(data["expires_at"]) if data.get("expires_at") else None
        ttl = max(MIN_HOLD, (deadline - now) if deadline else timedelta(minutes=30))
        reservation = Reservation.hold(
            shop_id=shop_id, reference=order_id, lines=lines, now=now, ttl=min(ttl, timedelta(days=7))
        )
        for item, quantity in items:
            item.reserve(quantity)
            uow.stock.save(item)
        uow.reservations.add(reservation)


@dataclass(frozen=True)
class OnOrderPaid(_OrderHandler):
    uow: UowFactory
    clock: Clock

    def __call__(self, envelope: dict[str, Any]) -> None:
        self.handle(envelope, self._apply)

    def _apply(self, uow: InventoryUnitOfWork, shop_id: UUID, order_id: str, data: dict[str, Any]) -> None:
        now = self.clock.now()
        reservation = uow.reservations.by_reference(order_id)
        held = reservation is not None and reservation.status is ReservationStatus.ACTIVE
        if reservation is not None and held:
            reservation.settle()
            uow.reservations.save(reservation)
            lines = [(x.variant_id, x.location_id, x.quantity) for x in reservation.lines]
        else:
            location = _location(uow, shop_id, None)
            lines = [(v, location.id, q) for v, q in _lines(data)]
        for variant_id, location_id, quantity in lines:
            item, is_new = _stock_item(uow, shop_id, variant_id, location_id)
            if held:
                item.release(quantity)
            movement = item.apply(
                -quantity,
                MovementReason.SALE,
                now=now,
                allow_negative=True,  # the customer paid: the sale always goes through
                reference=_order_reference(data),
            )
            uow.stock.add(item) if is_new else uow.stock.save(item)
            uow.movements.add(movement)


@dataclass(frozen=True)
class OnOrderHoldExtended(_OrderHandler):
    """`sales.order.hold-extended.v1`: the customer chose a transfer (PayPal, bank): keep the units longer."""

    uow: UowFactory
    clock: Clock

    def __call__(self, envelope: dict[str, Any]) -> None:
        self.handle(envelope, self._apply)

    def _apply(self, uow: InventoryUnitOfWork, shop_id: UUID, order_id: str, data: dict[str, Any]) -> None:
        reservation = uow.reservations.by_reference(order_id)
        if reservation is None or reservation.status is not ReservationStatus.ACTIVE:
            return
        until = datetime.fromisoformat(data["expires_at"])
        reservation.extend(min(until, self.clock.now() + timedelta(days=7)))
        uow.reservations.save(reservation)


@dataclass(frozen=True)
class OnOrderCancelled(_OrderHandler):
    uow: UowFactory

    def __call__(self, envelope: dict[str, Any]) -> None:
        self.handle(envelope, self._apply)

    def _apply(self, uow: InventoryUnitOfWork, shop_id: UUID, order_id: str, data: dict[str, Any]) -> None:
        reservation = uow.reservations.by_reference(order_id)
        if reservation is None or reservation.status is not ReservationStatus.ACTIVE:
            return
        reservation.release()
        for line in reservation.lines:
            item = uow.stock.get(line.variant_id, line.location_id, for_update=True)
            if item is not None:
                item.release(line.quantity)
                uow.stock.save(item)
        uow.reservations.save(reservation)
