from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Literal, Protocol, Self
from uuid import UUID

from gnango_kernel.money import Money

from inventory.domain.model import (
    Location,
    ShopSettings,
    StockItem,
    StockMovement,
    Supply,
    SupplyStatus,
    VariantRef,
)
from inventory.domain.operations import CountStatus, Reservation, StockCount, Transfer


class LocationRepository(Protocol):
    def get(self, location_id: UUID) -> Location | None: ...
    def default(self) -> Location | None: ...
    def all(self) -> list[Location]: ...
    def add(self, location: Location) -> None: ...


class StockItemRepository(Protocol):
    def get(self, variant_id: UUID, location_id: UUID, *, for_update: bool = False) -> StockItem | None: ...
    def for_variant(self, variant_id: UUID) -> list[StockItem]: ...
    def add(self, item: StockItem) -> None: ...
    def save(self, item: StockItem) -> None: ...
    def search(
        self,
        *,
        location_id: UUID | None,
        low_only: bool,
        variant_ids: list[UUID] | None,
        after: UUID | None,
        limit: int,
        category: CategoryFilter = None,
    ) -> list[StockItem]: ...
    def by_category(self, *, location_id: UUID | None, low_only: bool) -> list[CategoryStock]: ...
    def by_location(self) -> list[LocationValue]: ...
    def at_location(self, location_id: UUID, category: CategoryFilter = None) -> list[StockItem]:
        """Every stock line of a location (a count's snapshot)."""
        ...


UNCATEGORIZED: Literal["none"] = "none"
"""A category filter: a category id, UNCATEGORIZED (stock of products without a category) or None (all)."""
type CategoryFilter = UUID | Literal["none"] | None


@dataclass(frozen=True)
class CategoryStock:
    """Stock of one category (None: products without a category): lines, units on hand, cost value."""

    category_id: UUID | None
    lines: int
    on_hand: int
    value: Money | None


@dataclass(frozen=True)
class Provenance:
    """Where a variant's stock came from: its supply receptions grouped by provider (None: supplies
    recorded without a provider)."""

    provider_id: UUID | None
    quantity_received: int
    receptions: int
    first_received_at: datetime
    last_received_at: datetime
    last_unit_cost: Money | None


class MovementRepository(Protocol):
    def add(self, movement: StockMovement) -> None: ...
    def search(self, *, variant_id: UUID | None, after: UUID | None, limit: int) -> list[StockMovement]: ...
    def provenance(self, variant_id: UUID) -> list[Provenance]:
        """Supply receptions of the variant (all locations) per provider, most recent provider first."""
        ...


class SupplyRepository(Protocol):
    def get(self, supply_id: UUID, *, for_update: bool = False) -> Supply | None: ...
    def add(self, supply: Supply) -> None: ...
    def save(self, supply: Supply) -> None: ...
    def search(
        self, *, status: SupplyStatus | None, provider_id: UUID | None, after: UUID | None, limit: int
    ) -> list[Supply]: ...
    def received_between(self, start: datetime, end: datetime) -> list[Supply]:
        """Supplies received (fully or partly) with `start <= received_at < end`."""
        ...


class VariantRefRepository(Protocol):
    def get(self, variant_id: UUID) -> VariantRef | None: ...
    def upsert(self, ref: VariantRef) -> None: ...


class ShopSettingsRepository(Protocol):
    def get(self, shop_id: UUID) -> ShopSettings | None: ...
    def upsert(self, settings: ShopSettings) -> None: ...


class ReservationRepository(Protocol):
    def get(self, reservation_id: UUID, *, for_update: bool = False) -> Reservation | None: ...
    def by_reference(self, reference: str) -> Reservation | None: ...
    def add(self, reservation: Reservation) -> None: ...
    def save(self, reservation: Reservation) -> None: ...
    def expired(self, now: datetime, limit: int) -> list[Reservation]:
        """Active reservations past their deadline (in a system unit of work: of every shop)."""
        ...


class CountRepository(Protocol):
    def get(self, count_id: UUID, *, for_update: bool = False) -> StockCount | None: ...
    def add(self, count: StockCount) -> None: ...
    def save(self, count: StockCount) -> None: ...
    def search(self, *, status: CountStatus | None, after: UUID | None, limit: int) -> list[StockCount]: ...


class TransferRepository(Protocol):
    def add(self, transfer: Transfer) -> None: ...
    def search(self, *, after: UUID | None, limit: int) -> list[Transfer]: ...


@dataclass(frozen=True)
class LocationValue:
    location_id: UUID
    lines: int
    on_hand: int
    reserved: int
    value: Money | None


class InventoryUnitOfWork(Protocol):
    locations: LocationRepository
    reservations: ReservationRepository
    counts: CountRepository
    transfers: TransferRepository
    stock: StockItemRepository
    movements: MovementRepository
    supplies: SupplyRepository
    variants: VariantRefRepository
    shop_settings: ShopSettingsRepository

    def __enter__(self) -> Self: ...
    def __exit__(self, *exc: object) -> None: ...
    def commit(self) -> None: ...
    def inbox_seen(self, message_id: str, consumer: str) -> bool: ...
    def mark_inbox(self, message_id: str, consumer: str, message_type: str) -> None: ...


class UowFactory(Protocol):
    def __call__(self, shop_id: UUID | None = None, *, system: bool = False) -> InventoryUnitOfWork: ...
