"""Orders from sales-service move the stock (docs/domain/context-map.md):

- `sales.order.placed.v1`: hold the units until the payment deadline, or refuse the whole order
  (`inventory.reservation.held.v1` / `inventory.reservation.refused.v1` answer sales-service);
- `sales.order.paid.v1`: the units leave the stock as a sale. With a live hold they are its own; without
  one (a sale in the shop, a payment after the hold ended) sales-service already checked they were free:
  they are taken from the default location first, then the others, never from units held for another
  order. The stock never goes below zero: if two sales crossed, it stops at zero and the journal notes
  what was missing;
- `sales.order.hold-extended.v1`: the units wait longer (a transfer takes time);
- `sales.order.cancelled.v1`: the held units are available again.

The order id is the reservation's reference, so a replayed message finds the same reservation.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from gnango_kernel.clock import Clock

from inventory.application.ports import InventoryUnitOfWork, UowFactory
from inventory.application.use_cases import _location, _stock_item
from inventory.domain.model import MovementReason
from inventory.domain.operations import Reservation, ReservationLine, ReservationStatus, Shortage

log = logging.getLogger(__name__)


def _report_missing(shop_id: UUID, reference: str | None, variant_id: UUID, missing: int) -> None:
    """Units a paid sale should have taken but the stock lacked (two sales at once): the owner recounts."""
    if missing > 0:
        log.warning(
            "a paid sale found less stock than it took: the stock stopped at zero",
            extra={
                "gnango.shop_id": str(shop_id),
                "reference": reference,
                "variant_id": str(variant_id),
                "missing": missing,
            },
        )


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
        reference = _order_reference(data)
        if reservation is not None and reservation.status is ReservationStatus.ACTIVE:
            reservation.settle()
            uow.reservations.save(reservation)
            for line in reservation.lines:
                item, is_new = _stock_item(uow, shop_id, line.variant_id, line.location_id)
                item.release(line.quantity)
                # held units are on hand, unless a count found fewer meanwhile: the stock then stops at zero
                movement, missing = item.take_up_to(
                    line.quantity, MovementReason.SALE, now=now, reference=reference
                )
                uow.stock.add(item) if is_new else uow.stock.save(item)
                if movement is not None:
                    uow.movements.add(movement)
                _report_missing(shop_id, reference, line.variant_id, missing)
            return
        default = _location(uow, shop_id, None)
        locations = [default.id] + [x.id for x in uow.locations.all() if x.id != default.id]
        for variant_id, quantity in sorted(_lines(data), key=lambda x: str(x[0])):
            # what each location can give without touching units held for other orders
            plan, left = [], quantity
            for location_id in locations:
                found = uow.stock.get(variant_id, location_id, for_update=True)
                take = 0 if found is None else min(left, max(found.available, 0))
                if found is not None and take > 0:
                    plan.append((found, take))
                    left -= take
                if left == 0:
                    break
            note = f"{left} missing: the stock stopped at zero" if left else None
            for item, take in plan:
                movement = item.apply(-take, MovementReason.SALE, now=now, reference=reference, note=note)
                uow.stock.save(item)
                uow.movements.add(movement)
            _report_missing(shop_id, reference, variant_id, left)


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
