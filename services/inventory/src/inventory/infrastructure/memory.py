from __future__ import annotations

import copy
from datetime import datetime
from typing import Any
from uuid import UUID

from gnango_db.uow import InMemoryUnitOfWork, TrackingRepository
from gnango_kernel.errors import VersionConflict
from gnango_kernel.money import Money

from inventory.application.ports import (
    UNCATEGORIZED,
    CategoryFilter,
    CategoryStock,
    LocationValue,
    Provenance,
)
from inventory.domain.model import (
    Location,
    MovementReason,
    ShopSettings,
    StockItem,
    StockMovement,
    Supply,
    SupplyStatus,
    VariantRef,
)
from inventory.domain.operations import CountStatus, Reservation, ReservationStatus, StockCount, Transfer


def _save(store: dict, item: Any) -> None:  # type: ignore[type-arg]
    current = store.get(item.id)
    if current is None or current.version != item.version:
        raise VersionConflict("stale aggregate")
    item.version += 1
    store[item.id] = copy.deepcopy(item)


def _after(items: list[Any], after: UUID | None, limit: int) -> list[Any]:
    items = sorted(items, key=lambda i: i.id)
    return [copy.deepcopy(i) for i in items if after is None or i.id > after][:limit]


class _Shop:
    def __init__(self) -> None:
        self.locations: dict[UUID, Location] = {}
        self.stock: dict[UUID, StockItem] = {}
        self.movements: list[StockMovement] = []
        self.supplies: dict[UUID, Supply] = {}
        self.variants: dict[UUID, VariantRef] = {}
        self.reservations: dict[UUID, Reservation] = {}
        self.counts: dict[UUID, StockCount] = {}
        self.transfers: dict[UUID, Transfer] = {}


class MemLocations(TrackingRepository):
    def __init__(self, s: _Shop) -> None:
        super().__init__()
        self._s = s

    def get(self, location_id: UUID) -> Location | None:
        return copy.deepcopy(self._s.locations.get(location_id))

    def default(self) -> Location | None:
        return next((copy.deepcopy(loc) for loc in self._s.locations.values() if loc.is_default), None)

    def all(self) -> list[Location]:
        return [copy.deepcopy(loc) for loc in self._s.locations.values()]

    def add(self, location: Location) -> None:
        self._s.locations[location.id] = copy.deepcopy(location)


class MemStock(TrackingRepository):
    def __init__(self, s: _Shop) -> None:
        super().__init__()
        self._s = s

    def get(self, variant_id: UUID, location_id: UUID, *, for_update: bool = False) -> StockItem | None:
        item = next(
            (
                i
                for i in self._s.stock.values()
                if i.variant_id == variant_id and i.location_id == location_id
            ),
            None,
        )
        return self._track(copy.deepcopy(item)) if item else None

    def for_variant(self, variant_id: UUID) -> list[StockItem]:
        return [self._track(copy.deepcopy(i)) for i in self._s.stock.values() if i.variant_id == variant_id]

    def add(self, item: StockItem) -> None:
        self._s.stock[item.id] = copy.deepcopy(item)
        self._track(item)

    def save(self, item: StockItem) -> None:
        _save(self._s.stock, item)
        self._track(item)

    def search(
        self,
        *,
        location_id: UUID | None,
        low_only: bool,
        variant_ids: list[UUID] | None,
        after: UUID | None,
        limit: int,
        category: CategoryFilter = None,
    ) -> list[StockItem]:
        items = [
            i
            for i in self._s.stock.values()
            if (location_id is None or i.location_id == location_id)
            and (not low_only or i.is_low())
            and (variant_ids is None or i.variant_id in variant_ids)
            and (
                category is None
                or (i.category_id is None if category == UNCATEGORIZED else i.category_id == category)
            )
        ]
        return _after(items, after, limit)

    def by_category(self, *, location_id: UUID | None, low_only: bool) -> list[CategoryStock]:
        groups: dict[UUID | None, list[StockItem]] = {}
        for i in self.search(
            location_id=location_id, low_only=low_only, variant_ids=None, after=None, limit=10**9
        ):
            groups.setdefault(i.category_id, []).append(i)
        out = []
        for category_id, items in groups.items():
            values = [v for v in (i.value() for i in items) if v is not None]
            value = Money(sum(v.amount_minor for v in values), values[0].currency) if values else None
            out.append(CategoryStock(category_id, len(items), sum(max(i.on_hand, 0) for i in items), value))
        return out

    def by_location(self) -> list[LocationValue]:
        groups: dict[UUID, list[StockItem]] = {}
        for i in self._s.stock.values():
            groups.setdefault(i.location_id, []).append(i)
        out = []
        for location_id, items in groups.items():
            values = [v for v in (i.value() for i in items) if v is not None]
            value = Money(sum(v.amount_minor for v in values), values[0].currency) if values else None
            out.append(
                LocationValue(
                    location_id,
                    len(items),
                    sum(max(i.on_hand, 0) for i in items),
                    sum(i.reserved for i in items),
                    value,
                )
            )
        return out

    def at_location(self, location_id: UUID, category: CategoryFilter = None) -> list[StockItem]:
        return self.search(
            location_id=location_id,
            low_only=False,
            variant_ids=None,
            after=None,
            limit=10**9,
            category=category,
        )


class MemReservations(TrackingRepository):
    def __init__(self, s: _Shop, every: list[_Shop]) -> None:
        super().__init__()
        self._s, self._every = s, every

    def get(self, reservation_id: UUID, *, for_update: bool = False) -> Reservation | None:
        r = self._s.reservations.get(reservation_id)
        return self._track(copy.deepcopy(r)) if r else None

    def by_reference(self, reference: str) -> Reservation | None:
        r = next((r for r in self._s.reservations.values() if r.reference == reference), None)
        return self._track(copy.deepcopy(r)) if r else None

    def add(self, r: Reservation) -> None:
        self._s.reservations[r.id] = copy.deepcopy(r)
        self._track(r)

    def save(self, r: Reservation) -> None:
        _save(self._s.reservations, r)
        self._track(r)

    def expired(self, now: datetime, limit: int) -> list[Reservation]:
        shops = self._every or [self._s]  # system unit of work: every shop
        due = [
            r
            for shop in shops
            for r in shop.reservations.values()
            if r.status is ReservationStatus.ACTIVE and r.expires_at <= now
        ]
        return [copy.deepcopy(r) for r in sorted(due, key=lambda r: r.expires_at)][:limit]


class MemCounts(TrackingRepository):
    def __init__(self, s: _Shop) -> None:
        super().__init__()
        self._s = s

    def get(self, count_id: UUID, *, for_update: bool = False) -> StockCount | None:
        c = self._s.counts.get(count_id)
        return self._track(copy.deepcopy(c)) if c else None

    def add(self, c: StockCount) -> None:
        self._s.counts[c.id] = copy.deepcopy(c)
        self._track(c)

    def save(self, c: StockCount) -> None:
        _save(self._s.counts, c)
        self._track(c)

    def search(self, *, status: CountStatus | None, after: UUID | None, limit: int) -> list[StockCount]:
        items = sorted(
            (c for c in self._s.counts.values() if status is None or c.status is status),
            key=lambda c: c.id,
            reverse=True,
        )
        return [copy.deepcopy(c) for c in items if after is None or c.id < after][:limit]


class MemTransfers(TrackingRepository):
    def __init__(self, s: _Shop) -> None:
        super().__init__()
        self._s = s

    def add(self, t: Transfer) -> None:
        self._s.transfers[t.id] = copy.deepcopy(t)
        self._track(t)

    def search(self, *, after: UUID | None, limit: int) -> list[Transfer]:
        items = sorted(self._s.transfers.values(), key=lambda t: t.id, reverse=True)
        return [copy.deepcopy(t) for t in items if after is None or t.id < after][:limit]


class MemMovements:
    def __init__(self, s: _Shop) -> None:
        self._s = s

    def add(self, movement: StockMovement) -> None:
        self._s.movements.append(movement)

    def provenance(self, variant_id: UUID) -> list[Provenance]:
        groups: dict[UUID | None, list[StockMovement]] = {}
        for m in self._s.movements:
            if m.variant_id == variant_id and m.reason is MovementReason.SUPPLY:
                groups.setdefault(m.provider_id, []).append(m)
        result = []
        for provider_id, moves in groups.items():
            moves.sort(key=lambda m: (m.occurred_at, m.id))
            result.append(
                Provenance(
                    provider_id,
                    sum(m.quantity for m in moves),
                    len(moves),
                    moves[0].occurred_at,
                    moves[-1].occurred_at,
                    moves[-1].unit_cost,
                )
            )
        return sorted(result, key=lambda p: p.last_received_at, reverse=True)

    def search(self, *, variant_id: UUID | None, after: UUID | None, limit: int) -> list[StockMovement]:
        items = [m for m in self._s.movements if variant_id is None or m.variant_id == variant_id]
        items = sorted(items, key=lambda m: m.id, reverse=True)  # newest first
        return [m for m in items if after is None or m.id < after][:limit]


class MemSupplies(TrackingRepository):
    def __init__(self, s: _Shop) -> None:
        super().__init__()
        self._s = s

    def get(self, supply_id: UUID, *, for_update: bool = False) -> Supply | None:
        supply = self._s.supplies.get(supply_id)
        return self._track(copy.deepcopy(supply)) if supply else None

    def add(self, supply: Supply) -> None:
        self._s.supplies[supply.id] = copy.deepcopy(supply)
        self._track(supply)

    def save(self, supply: Supply) -> None:
        _save(self._s.supplies, supply)
        self._track(supply)

    def received_between(self, start: datetime, end: datetime) -> list[Supply]:
        return [
            copy.deepcopy(s)
            for s in self._s.supplies.values()
            if s.received_at is not None and start <= s.received_at < end
        ]

    def search(
        self, *, status: SupplyStatus | None, provider_id: UUID | None, after: UUID | None, limit: int
    ) -> list[Supply]:
        items = [
            s
            for s in self._s.supplies.values()
            if (status is None or s.status is status)
            and (provider_id is None or s.provider_id == provider_id)
        ]
        return _after(items, after, limit)


class MemVariants:
    def __init__(self, s: _Shop) -> None:
        self._s = s

    def get(self, variant_id: UUID) -> VariantRef | None:
        return copy.deepcopy(self._s.variants.get(variant_id))

    def upsert(self, ref: VariantRef) -> None:
        self._s.variants[ref.variant_id] = copy.deepcopy(ref)


class MemSettings:
    def __init__(self, store: dict[UUID, ShopSettings]) -> None:
        self._d = store

    def get(self, shop_id: UUID) -> ShopSettings | None:
        return copy.deepcopy(self._d.get(shop_id))

    def upsert(self, settings: ShopSettings) -> None:
        self._d[settings.shop_id] = copy.deepcopy(settings)


class InMemoryInventoryUow(InMemoryUnitOfWork):
    def __init__(self) -> None:
        super().__init__()
        self._shops: dict[UUID | None, _Shop] = {}
        self.shop_settings = MemSettings({})

    def __call__(self, shop_id: UUID | None = None, *, system: bool = False) -> InMemoryInventoryUow:
        shop = self._shops.setdefault(shop_id, _Shop())
        self.locations, self.stock, self.movements = MemLocations(shop), MemStock(shop), MemMovements(shop)
        self.supplies, self.variants = MemSupplies(shop), MemVariants(shop)
        # a system unit of work (shop None) sees every shop's reservations, like RLS bypass in SQL
        every = list(self._shops.values()) if shop_id is None else []
        self.reservations = MemReservations(shop, every)
        self.counts, self.transfers = MemCounts(shop), MemTransfers(shop)
        return self

    def _repositories(self) -> list[TrackingRepository]:
        return [self.stock, self.supplies, self.reservations, self.counts, self.transfers]
