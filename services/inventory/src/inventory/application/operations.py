"""Stock operations: reservations for orders being paid, inventory counts, transfers, supplier returns and
valuation."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from uuid import UUID

from gnango_kernel.clock import Clock
from gnango_kernel.errors import DomainError, NotFound
from gnango_kernel.money import Money
from gnango_kernel.permissions import Actor, Permission

from inventory.application.ports import (
    CategoryFilter,
    CategoryStock,
    InventoryUnitOfWork,
    LocationValue,
    UowFactory,
)
from inventory.application.use_cases import (
    _check_version,
    _location,
    _page,
    _stock_item,
)
from inventory.domain.model import InsufficientStock, MovementReason, StockItem, Supply
from inventory.domain.operations import (
    CountSnapshot,
    CountStatus,
    Reservation,
    ReservationLine,
    StockCount,
    Transfer,
    TransferLine,
)

DEFAULT_HOLD = timedelta(minutes=30)  # an order not paid within 30 minutes gives its units back


def _save(uow: InventoryUnitOfWork, item: StockItem, is_new: bool) -> None:
    uow.stock.add(item) if is_new else uow.stock.save(item)


# --- reservations ----------------------------------------------------------------------------------------
@dataclass(frozen=True)
class ReserveStock:
    """Hold units for an order (sales-service, payment page). Idempotent on the order reference: retrying
    returns the same reservation. All lines or none: one missing unit refuses the whole order."""

    uow: UowFactory
    clock: Clock

    def __call__(
        self,
        actor: Actor,
        *,
        reference: str,
        lines: list[tuple[UUID, int]],
        location_id: UUID | None = None,
        ttl: timedelta = DEFAULT_HOLD,
    ) -> Reservation:
        actor.require(Permission.STOCK_RESERVE)
        now = self.clock.now()
        with self.uow(actor.shop_id) as uow:
            existing = uow.reservations.by_reference(reference.strip())
            if existing is not None:
                return existing
            location = _location(uow, actor.shop_id, location_id)
            held = [ReservationLine(variant_id, location.id, quantity) for variant_id, quantity in lines]
            reservation = Reservation.hold(
                shop_id=actor.shop_id, reference=reference, lines=held, now=now, ttl=ttl
            )
            items = []
            for line in held:  # check every line first: all or nothing
                item = uow.stock.get(line.variant_id, line.location_id, for_update=True)
                available = item.available if item else 0
                if item is None or line.quantity > available:
                    raise InsufficientStock(
                        f"only {available} available", available=available, requested=line.quantity
                    )
                items.append((item, line.quantity))
            for item, quantity in items:
                item.reserve(quantity)
                uow.stock.save(item)
            uow.reservations.add(reservation)
            uow.commit()
        return reservation


def _reservation(uow: InventoryUnitOfWork, reservation_id: UUID) -> Reservation:
    reservation = uow.reservations.get(reservation_id, for_update=True)
    if reservation is None:
        raise NotFound("reservation not found")
    return reservation


def _give_back(uow: InventoryUnitOfWork, reservation: Reservation) -> None:
    for line in reservation.lines:
        item = uow.stock.get(line.variant_id, line.location_id, for_update=True)
        if item is not None:
            item.release(line.quantity)
            uow.stock.save(item)


@dataclass(frozen=True)
class ConfirmReservation:
    """The order is paid: the held units leave the stock as a sale."""

    uow: UowFactory
    clock: Clock

    def __call__(self, actor: Actor, reservation_id: UUID) -> Reservation:
        actor.require(Permission.STOCK_RESERVE)
        now = self.clock.now()
        with self.uow(actor.shop_id) as uow:
            reservation = _reservation(uow, reservation_id)
            reservation.confirm(now)
            for line in reservation.lines:
                item = uow.stock.get(line.variant_id, line.location_id, for_update=True)
                if item is None:  # the reservation created no line: impossible unless data was edited
                    raise NotFound("stock line not found")
                item.release(line.quantity)
                # held units are on hand, unless a count found fewer meanwhile: the stock stops at zero
                movement, _ = item.take_up_to(
                    line.quantity,
                    MovementReason.SALE,
                    now=now,
                    reference=f"order:{reservation.reference}"[:100],
                    actor_id=actor.user_id,
                )
                uow.stock.save(item)
                if movement is not None:
                    uow.movements.add(movement)
            uow.reservations.save(reservation)
            uow.commit()
        return reservation


@dataclass(frozen=True)
class ReleaseReservation:
    """The order is cancelled: the held units are available again."""

    uow: UowFactory

    def __call__(self, actor: Actor, reservation_id: UUID) -> Reservation:
        actor.require(Permission.STOCK_RESERVE)
        with self.uow(actor.shop_id) as uow:
            reservation = _reservation(uow, reservation_id)
            reservation.release()
            _give_back(uow, reservation)
            uow.reservations.save(reservation)
            uow.commit()
        return reservation


@dataclass(frozen=True)
class GetReservation:
    uow: UowFactory

    def __call__(self, actor: Actor, reservation_id: UUID) -> Reservation:
        actor.require(Permission.STOCK_READ)
        with self.uow(actor.shop_id) as uow:
            reservation = uow.reservations.get(reservation_id)
        if reservation is None:
            raise NotFound("reservation not found")
        return reservation


@dataclass(frozen=True)
class ExpireReservations:
    """Worker, every minute: unpaid orders give their units back. Returns how many expired."""

    uow: UowFactory
    clock: Clock
    batch: int = 200

    def __call__(self) -> int:
        now = self.clock.now()
        with self.uow(system=True) as uow:
            due = [(r.shop_id, r.id) for r in uow.reservations.expired(now, self.batch)]
        for shop_id, reservation_id in due:
            with self.uow(shop_id) as uow:
                reservation = uow.reservations.get(reservation_id, for_update=True)
                if reservation is None or not reservation.is_expired(now):
                    continue  # confirmed or released meanwhile
                reservation.expire(now)
                _give_back(uow, reservation)
                uow.reservations.save(reservation)
                uow.commit()
        return len(due)


@dataclass(frozen=True)
class RepublishStock:
    """Operations: emit inventory.stock.changed.v1 (reason `snapshot`) for every stock line of a shop, so
    consumers (sales-service availability) rebuild their projections. Harmless to run twice."""

    uow: UowFactory
    batch: int = 200

    def __call__(self, shop_id: UUID) -> int:
        count, after = 0, None
        while True:
            with self.uow(shop_id) as uow:
                items = uow.stock.search(
                    location_id=None, low_only=False, variant_ids=None, after=after, limit=self.batch
                )
                for item in items:
                    item.announce()
                    uow.stock.save(item)
                uow.commit()
            count += len(items)
            if len(items) < self.batch:
                return count
            after = items[-1].id


# --- transfers -------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class TransferStock:
    """Move goods between two locations at their average cost (the destination's average follows)."""

    uow: UowFactory
    clock: Clock

    def __call__(
        self,
        actor: Actor,
        *,
        from_location_id: UUID,
        to_location_id: UUID,
        lines: list[tuple[UUID, int]],
        note: str | None = None,
    ) -> Transfer:
        actor.require(Permission.STOCK_TRANSFER)
        now = self.clock.now()
        with self.uow(actor.shop_id) as uow:
            source = _location(uow, actor.shop_id, from_location_id)
            target = _location(uow, actor.shop_id, to_location_id)
            planned: list[tuple[StockItem, TransferLine]] = []
            for variant_id, quantity in lines:
                item = uow.stock.get(variant_id, source.id, for_update=True)
                available = item.available if item else 0
                if item is None or quantity > available:
                    label = item.label if item else str(variant_id)[:8]
                    raise InsufficientStock(
                        f"only {available} of '{label}' available here",
                        available=available,
                        requested=quantity,
                    )
                planned.append((item, TransferLine(variant_id, item.label, quantity, item.avg_cost)))
            transfer = Transfer.make(
                shop_id=actor.shop_id,
                from_location_id=source.id,
                to_location_id=target.id,
                lines=[line for _, line in planned],
                now=now,
                by=actor.user_id,
                note=note,
            )
            for item, line in planned:
                out = item.apply(
                    -line.quantity,
                    MovementReason.TRANSFER,
                    now=now,
                    reference=transfer.reference,
                    note=transfer.note,
                    actor_id=actor.user_id,
                )
                uow.stock.save(item)
                uow.movements.add(out)
                dest, is_new = _stock_item(uow, actor.shop_id, line.variant_id, target.id, line.label)
                movement_in = dest.apply(
                    line.quantity,
                    MovementReason.TRANSFER,
                    now=now,
                    unit_cost=line.unit_cost,
                    reference=transfer.reference,
                    note=transfer.note,
                    actor_id=actor.user_id,
                )
                _save(uow, dest, is_new)
                uow.movements.add(movement_in)
            uow.transfers.add(transfer)
            uow.commit()
        return transfer


@dataclass(frozen=True)
class ListTransfers:
    uow: UowFactory

    def __call__(self, actor: Actor, *, after: UUID | None = None, limit: int = 50) -> list[Transfer]:
        actor.require(Permission.STOCK_READ)
        with self.uow(actor.shop_id) as uow:
            return uow.transfers.search(after=after, limit=_page(limit))


# --- inventory counts ------------------------------------------------------------------------------------
def _snapshot(item: StockItem) -> CountSnapshot:
    return CountSnapshot(item.variant_id, item.label, item.on_hand, item.avg_cost)


@dataclass(frozen=True)
class StartCount:
    uow: UowFactory
    clock: Clock

    def __call__(
        self,
        actor: Actor,
        *,
        location_id: UUID | None = None,
        category: CategoryFilter = None,
        name: str = "",
    ) -> StockCount:
        actor.require(Permission.STOCK_COUNT)
        with self.uow(actor.shop_id) as uow:
            location = _location(uow, actor.shop_id, location_id)
            items = uow.stock.at_location(location.id, category)
            count = StockCount.start(
                shop_id=actor.shop_id,
                location_id=location.id,
                snapshot=[_snapshot(i) for i in items if i.on_hand != 0 or i.min_level > 0],
                now=self.clock.now(),
                by=actor.user_id,
                name=name,
                category_id=category if isinstance(category, UUID) else None,
            )
            uow.counts.add(count)
            uow.commit()
        return count


def _count(uow: InventoryUnitOfWork, count_id: UUID, expected_version: int | None) -> StockCount:
    count = uow.counts.get(count_id, for_update=True)
    if count is None:
        raise NotFound("count not found")
    _check_version(count, expected_version)
    return count


@dataclass(frozen=True)
class EnterCounts:
    """Counters enter what they find. A product found but not listed joins the count (scan it)."""

    uow: UowFactory

    def __call__(
        self,
        actor: Actor,
        count_id: UUID,
        *,
        counted: dict[UUID, int | None],
        expected_version: int | None = None,
    ) -> StockCount:
        actor.require(Permission.STOCK_COUNT)
        with self.uow(actor.shop_id) as uow:
            count = _count(uow, count_id, expected_version)
            found = {}
            for variant_id in counted:
                if count.line(variant_id) is None:
                    item = uow.stock.get(variant_id, count.location_id)
                    ref = uow.variants.get(variant_id)
                    if item is None and ref is None:
                        raise NotFound("unknown product")
                    found[variant_id] = (
                        _snapshot(item)
                        if item
                        else CountSnapshot(variant_id, ref.label if ref else "", 0, None)
                    )
            count.enter(counted, found)
            uow.counts.save(count)
            uow.commit()
        return count


@dataclass(frozen=True)
class ValidateCount:
    """Owner: post the differences (counted - expected) as COUNT movements; uncounted lines are kept."""

    uow: UowFactory
    clock: Clock

    def __call__(self, actor: Actor, count_id: UUID, *, expected_version: int | None = None) -> StockCount:
        actor.require(Permission.STOCK_ADJUST)
        now = self.clock.now()
        with self.uow(actor.shop_id) as uow:
            count = _count(uow, count_id, expected_version)
            for line in count.validate(now=now, by=actor.user_id):
                item, is_new = _stock_item(uow, actor.shop_id, line.variant_id, count.location_id, line.label)
                # the shelf is the truth; units sold since the count began already left: stop at zero
                difference = max(line.difference or 0, -item.on_hand)
                if difference == 0:
                    continue
                movement = item.apply(
                    difference,
                    MovementReason.COUNT,
                    now=now,
                    reference=f"count:{count.id}",
                    note=count.name or None,
                    actor_id=actor.user_id,
                )
                _save(uow, item, is_new)
                uow.movements.add(movement)
            uow.counts.save(count)
            uow.commit()
        return count


@dataclass(frozen=True)
class CancelCount:
    uow: UowFactory

    def __call__(self, actor: Actor, count_id: UUID, *, expected_version: int | None = None) -> StockCount:
        actor.require(Permission.STOCK_COUNT)
        with self.uow(actor.shop_id) as uow:
            count = _count(uow, count_id, expected_version)
            count.cancel()
            uow.counts.save(count)
            uow.commit()
        return count


@dataclass(frozen=True)
class GetCount:
    uow: UowFactory

    def __call__(self, actor: Actor, count_id: UUID) -> StockCount:
        actor.require(Permission.STOCK_READ)
        with self.uow(actor.shop_id) as uow:
            count = uow.counts.get(count_id)
        if count is None:
            raise NotFound("count not found")
        return count


@dataclass(frozen=True)
class ListCounts:
    uow: UowFactory

    def __call__(
        self, actor: Actor, *, status: CountStatus | None = None, after: UUID | None = None, limit: int = 50
    ) -> list[StockCount]:
        actor.require(Permission.STOCK_READ)
        with self.uow(actor.shop_id) as uow:
            return uow.counts.search(status=status, after=after, limit=_page(limit))


# --- supplier returns ------------------------------------------------------------------------------------
@dataclass(frozen=True)
class ReturnToProvider:
    """Owner: received goods go back to the provider (damaged, wrong item). Stock leaves the supply's
    location; the average cost does not change."""

    uow: UowFactory
    clock: Clock

    def __call__(
        self,
        actor: Actor,
        supply_id: UUID,
        *,
        quantities: dict[UUID, int],
        reason: str | None = None,
        expected_version: int | None = None,
    ) -> Supply:
        actor.require(Permission.STOCK_ADJUST)
        now = self.clock.now()
        with self.uow(actor.shop_id) as uow:
            supply = uow.supplies.get(supply_id, for_update=True)
            if supply is None:
                raise NotFound("supply not found")
            _check_version(supply, expected_version)
            if supply.location_id is None:
                raise DomainError("this supply was never received", code="NOT_RECEIVED")
            for line, quantity in supply.return_to_provider(quantities=quantities, now=now, reason=reason):
                item = uow.stock.get(line.variant_id, supply.location_id, for_update=True)
                if item is None or quantity > item.available:
                    available = item.available if item else 0
                    raise InsufficientStock(
                        f"only {available} of '{line.label}' left to return",
                        available=available,
                        requested=quantity,
                    )
                movement = item.apply(
                    -quantity,
                    MovementReason.RETURN,
                    now=now,
                    reference=f"supply:{supply.id}",
                    note=(reason or "").strip()[:500] or None,
                    actor_id=actor.user_id,
                    provider_id=supply.provider_id,
                )
                uow.stock.save(item)
                uow.movements.add(movement)
            uow.supplies.save(supply)
            uow.commit()
        return supply


# --- valuation -------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class Valuation:
    units: int
    reserved: int
    lines: int
    value: Money | None
    by_location: list[LocationValue]
    by_category: list[CategoryStock]


@dataclass(frozen=True)
class ValueStock:
    """Units, reserved units and cost value of the stock, per location and per category."""

    uow: UowFactory

    def __call__(self, actor: Actor) -> Valuation:
        actor.require(Permission.STOCK_READ)
        with self.uow(actor.shop_id) as uow:
            locations = uow.stock.by_location()
            categories = uow.stock.by_category(location_id=None, low_only=False)
        values = [v.value for v in locations if v.value is not None]
        total: Money | None = None
        for value in values:
            total = value if total is None else total + value
        return Valuation(
            units=sum(v.on_hand for v in locations),
            reserved=sum(v.reserved for v in locations),
            lines=sum(v.lines for v in locations),
            value=total,
            by_location=locations,
            by_category=sorted(categories, key=lambda r: (-r.on_hand, str(r.category_id))),
        )
