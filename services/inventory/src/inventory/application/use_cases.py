"""Inventory use cases."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from gnango_kernel.clock import Clock
from gnango_kernel.errors import DomainError, NotFound, VersionConflict
from gnango_kernel.money import Currency, Money
from gnango_kernel.permissions import Actor, Permission

from inventory.application.ports import (
    CategoryFilter,
    CategoryStock,
    InventoryUnitOfWork,
    Provenance,
    UowFactory,
)
from inventory.domain.model import (
    Location,
    MovementReason,
    ShopSettings,
    StockItem,
    StockMovement,
    Supply,
    SupplyLineSpec,
    SupplyStatus,
    VariantRef,
)

MAX_PAGE = 200
DEFAULT_LOCATION_NAME = "Boutique"


def _page(limit: int) -> int:
    return max(1, min(limit, MAX_PAGE))


def _check_version(aggregate: Any, expected: int | None) -> None:
    if expected is not None and aggregate.version != expected:
        raise VersionConflict(f"resource was modified (current version {aggregate.version})")


def _default_location(uow: InventoryUnitOfWork, shop_id: UUID) -> Location:
    location = uow.locations.default()
    if location is None:
        location = Location.create(shop_id=shop_id, name=DEFAULT_LOCATION_NAME, is_default=True)
        uow.locations.add(location)
    return location


def _location(uow: InventoryUnitOfWork, shop_id: UUID, location_id: UUID | None) -> Location:
    if location_id is None:
        return _default_location(uow, shop_id)
    location = uow.locations.get(location_id)
    if location is None:
        raise NotFound("location not found")
    return location


def _stock_item(
    uow: InventoryUnitOfWork, shop_id: UUID, variant_id: UUID, location_id: UUID, label: str = ""
) -> tuple[StockItem, bool]:
    item = uow.stock.get(variant_id, location_id, for_update=True)
    if item is not None:
        return item, False
    ref = uow.variants.get(variant_id)
    item = StockItem.open(
        shop_id=shop_id,
        variant_id=variant_id,
        location_id=location_id,
        label=ref.label if ref else label,
        min_level=ref.min_stock if ref else 0,
        category_id=ref.category_id if ref else None,
    )
    return item, True


def _allow_negative(uow: InventoryUnitOfWork, shop_id: UUID) -> bool:
    settings = uow.shop_settings.get(shop_id)
    return bool(settings and settings.allow_negative_stock)


# --- locations -------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class CreateLocation:
    uow: UowFactory

    def __call__(self, actor: Actor, *, name: str) -> Location:
        actor.require(Permission.LOCATIONS_MANAGE)
        with self.uow(actor.shop_id) as uow:
            is_first = uow.locations.default() is None
            location = Location.create(shop_id=actor.shop_id, name=name, is_default=is_first)
            if any(loc.name.lower() == location.name.lower() for loc in uow.locations.all()):
                raise DomainError(f"location '{location.name}' already exists", code="DUPLICATE_LOCATION")
            uow.locations.add(location)
            uow.commit()
        return location


@dataclass(frozen=True)
class ListLocations:
    uow: UowFactory

    def __call__(self, actor: Actor) -> list[Location]:
        actor.require(Permission.STOCK_READ)
        with self.uow(actor.shop_id) as uow:
            locations = uow.locations.all()
            if not locations:
                locations = [_default_location(uow, actor.shop_id)]
                uow.commit()
        return sorted(locations, key=lambda loc: (not loc.is_default, loc.name.lower()))


# --- stock -----------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class AdjustStock:
    uow: UowFactory
    clock: Clock

    def __call__(
        self,
        actor: Actor,
        *,
        variant_id: UUID,
        quantity: int,
        reason: MovementReason,
        location_id: UUID | None = None,
        note: str | None = None,
        unit_cost: Money | None = None,
    ) -> tuple[StockItem, StockMovement]:
        actor.require(Permission.STOCK_ADJUST)
        if reason not in (MovementReason.ADJUSTMENT, MovementReason.LOSS):
            raise DomainError("manual movements are adjustments or losses", code="INVALID_REASON")
        with self.uow(actor.shop_id) as uow:
            location = _location(uow, actor.shop_id, location_id)
            item, is_new = _stock_item(uow, actor.shop_id, variant_id, location.id)
            movement = item.apply(
                quantity,
                reason,
                now=self.clock.now(),
                unit_cost=unit_cost,
                allow_negative=_allow_negative(uow, actor.shop_id),
                note=note,
                actor_id=actor.user_id,
            )
            uow.stock.add(item) if is_new else uow.stock.save(item)
            uow.movements.add(movement)
            uow.commit()
        return item, movement


@dataclass(frozen=True)
class ListStock:
    uow: UowFactory

    def __call__(
        self,
        actor: Actor,
        *,
        location_id: UUID | None = None,
        low_only: bool = False,
        variant_ids: list[UUID] | None = None,
        after: UUID | None = None,
        limit: int = 50,
        category: CategoryFilter = None,
    ) -> list[StockItem]:
        actor.require(Permission.STOCK_READ)
        with self.uow(actor.shop_id) as uow:
            return uow.stock.search(
                location_id=location_id,
                low_only=low_only,
                variant_ids=variant_ids,
                after=after,
                limit=_page(limit),
                category=category,
            )


@dataclass(frozen=True)
class StockByCategory:
    """Units on hand (and cost value) per product category, same filters as the stock list."""

    uow: UowFactory

    def __call__(
        self, actor: Actor, *, location_id: UUID | None = None, low_only: bool = False
    ) -> list[CategoryStock]:
        actor.require(Permission.STOCK_READ)
        with self.uow(actor.shop_id) as uow:
            rows = uow.stock.by_category(location_id=location_id, low_only=low_only)
        return sorted(rows, key=lambda r: (-r.on_hand, str(r.category_id)))


@dataclass(frozen=True)
class GetVariantStock:
    uow: UowFactory

    def __call__(self, actor: Actor, variant_id: UUID) -> list[StockItem]:
        actor.require(Permission.STOCK_READ)
        with self.uow(actor.shop_id) as uow:
            return uow.stock.for_variant(variant_id)


@dataclass(frozen=True)
class ListMovements:
    uow: UowFactory

    def __call__(
        self, actor: Actor, *, variant_id: UUID | None = None, after: UUID | None = None, limit: int = 50
    ) -> list[StockMovement]:
        actor.require(Permission.STOCK_READ)
        with self.uow(actor.shop_id) as uow:
            return uow.movements.search(variant_id=variant_id, after=after, limit=_page(limit))


@dataclass(frozen=True)
class GetProvenance:
    """Which providers a product variant came from, with quantities, dates and last landed cost."""

    uow: UowFactory

    def __call__(self, actor: Actor, variant_id: UUID) -> list[Provenance]:
        actor.require(Permission.STOCK_READ)
        with self.uow(actor.shop_id) as uow:
            return uow.movements.provenance(variant_id)


# --- supplies --------------------------------------------------------------------------------------------
def _labelled(uow: InventoryUnitOfWork, specs: list[SupplyLineSpec]) -> list[SupplyLineSpec]:
    labelled = []
    for spec in specs:
        ref = uow.variants.get(spec.variant_id)
        if ref is not None and not ref.active:
            raise DomainError(f"'{ref.label}' is archived", code="VARIANT_ARCHIVED")
        label = spec.label or (ref.label if ref else "")
        labelled.append(SupplyLineSpec(spec.variant_id, spec.quantity, spec.unit_cost, label))
    return labelled


def _check_shop_currency(uow: InventoryUnitOfWork, shop_id: UUID, currency: Currency) -> None:
    settings = uow.shop_settings.get(shop_id)
    if settings and settings.currency is not currency:
        raise DomainError(
            f"supplies are recorded in the shop currency {settings.currency}",
            code="SUPPLY_CURRENCY_MUST_BE_SHOP_CURRENCY",
        )


@dataclass(frozen=True)
class CreateSupply:
    uow: UowFactory

    def __call__(
        self,
        actor: Actor,
        *,
        currency: Currency,
        lines: list[SupplyLineSpec],
        provider_id: UUID | None = None,
        fees: Money | None = None,
        discount: Money | None = None,
        reference: str | None = None,
        notes: str | None = None,
    ) -> Supply:
        actor.require(Permission.SUPPLY_WRITE)
        with self.uow(actor.shop_id) as uow:
            _check_shop_currency(uow, actor.shop_id, currency)
            supply = Supply.create(
                shop_id=actor.shop_id,
                currency=currency,
                lines=_labelled(uow, lines),
                provider_id=provider_id,
                fees=fees,
                discount=discount,
                reference=reference,
                notes=notes,
            )
            uow.supplies.add(supply)
            uow.commit()
        return supply


@dataclass(frozen=True)
class UpdateSupply:
    uow: UowFactory

    def __call__(
        self,
        actor: Actor,
        supply_id: UUID,
        *,
        expected_version: int,
        lines: list[SupplyLineSpec] | None = None,
        **changes: Any,
    ) -> Supply:
        actor.require(Permission.SUPPLY_WRITE)
        with self.uow(actor.shop_id) as uow:
            supply = uow.supplies.get(supply_id, for_update=True)
            if supply is None:
                raise NotFound("supply not found")
            _check_version(supply, expected_version)
            supply.update(lines=_labelled(uow, lines) if lines is not None else None, **changes)
            uow.supplies.save(supply)
            uow.commit()
        return supply


@dataclass(frozen=True)
class ChangeSupplyStatus:
    uow: UowFactory

    def __call__(self, actor: Actor, supply_id: UUID, *, action: str, expected_version: int) -> Supply:
        actor.require(Permission.SUPPLY_WRITE)
        with self.uow(actor.shop_id) as uow:
            supply = uow.supplies.get(supply_id, for_update=True)
            if supply is None:
                raise NotFound("supply not found")
            _check_version(supply, expected_version)
            {"order": supply.mark_ordered, "cancel": supply.cancel}[action]()
            uow.supplies.save(supply)
            uow.commit()
        return supply


@dataclass(frozen=True)
class ReceiveSupply:
    """Receive goods: stock goes up at the landed cost and the weighted-average cost is updated."""

    uow: UowFactory
    clock: Clock

    def __call__(
        self,
        actor: Actor,
        supply_id: UUID,
        *,
        location_id: UUID | None = None,
        quantities: dict[UUID, int] | None = None,
        expected_version: int | None = None,
    ) -> tuple[Supply, list[StockItem]]:
        actor.require(Permission.SUPPLY_RECEIVE)
        now = self.clock.now()
        with self.uow(actor.shop_id) as uow:
            supply = uow.supplies.get(supply_id, for_update=True)
            if supply is None:
                raise NotFound("supply not found")
            _check_version(supply, expected_version)
            location = _location(uow, actor.shop_id, location_id or supply.location_id)
            receptions = supply.receive(location_id=location.id, now=now, quantities=quantities)
            items = []
            for reception in receptions:
                item, is_new = _stock_item(
                    uow, actor.shop_id, reception.line.variant_id, location.id, reception.line.label
                )
                movement = item.apply(
                    reception.quantity,
                    MovementReason.SUPPLY,
                    now=now,
                    unit_cost=reception.landed_unit_cost,
                    reference=f"supply:{supply.id}",
                    actor_id=actor.user_id,
                    provider_id=supply.provider_id,
                )
                uow.stock.add(item) if is_new else uow.stock.save(item)
                uow.movements.add(movement)
                items.append(item)
            uow.supplies.save(supply)
            uow.commit()
        return supply, items


@dataclass(frozen=True)
class GetSupply:
    uow: UowFactory

    def __call__(self, actor: Actor, supply_id: UUID) -> Supply:
        actor.require(Permission.STOCK_READ)
        with self.uow(actor.shop_id) as uow:
            supply = uow.supplies.get(supply_id)
        if supply is None:
            raise NotFound("supply not found")
        return supply


@dataclass(frozen=True)
class MonthlySupplySpending:
    """What the shop spent on supplies each month (by the day they were received): the cost side of the
    monthly analysis. Returns (month "YYYY-MM", number of supplies, total) in the shop's currency order."""

    uow: UowFactory

    def __call__(self, actor: Actor, *, start: datetime, end: datetime) -> list[tuple[str, int, Money]]:
        actor.require(Permission.STOCK_READ)
        with self.uow(actor.shop_id) as uow:
            supplies = uow.supplies.received_between(start, end)
        months: dict[tuple[str, Currency], tuple[int, Money]] = {}
        for s in supplies:
            assert s.received_at is not None
            key = (s.received_at.strftime("%Y-%m"), s.currency)
            count, total = months.get(key, (0, Money.zero(s.currency)))
            months[key] = (count + 1, total + s.total)
        return [(m, count, total) for (m, _), (count, total) in sorted(months.items())]


@dataclass(frozen=True)
class ListSupplies:
    uow: UowFactory

    def __call__(
        self,
        actor: Actor,
        *,
        status: SupplyStatus | None = None,
        provider_id: UUID | None = None,
        after: UUID | None = None,
        limit: int = 50,
    ) -> list[Supply]:
        actor.require(Permission.STOCK_READ)
        with self.uow(actor.shop_id) as uow:
            return uow.supplies.search(
                status=status, provider_id=provider_id, after=after, limit=_page(limit)
            )


# --- event handlers --------------------------------------------------------------------------------------
CONSUMER = "inventory"


@dataclass(frozen=True)
class OnShopChanged:
    """account.shop.created.v1 / updated.v1 -> settings projection + default location."""

    uow: UowFactory

    def __call__(self, envelope: dict[str, Any]) -> None:
        shop_id = UUID(envelope["shopid"])
        with self.uow(shop_id) as uow:
            if uow.inbox_seen(envelope["id"], CONSUMER):
                return
            current = uow.shop_settings.get(shop_id)
            uow.shop_settings.upsert(
                ShopSettings(
                    shop_id,
                    Currency(envelope["data"]["currency"]),
                    current.allow_negative_stock if current else False,
                )
            )
            _default_location(uow, shop_id)
            uow.mark_inbox(envelope["id"], CONSUMER, envelope["type"])
            uow.commit()


@dataclass(frozen=True)
class OnProductChanged:
    """catalog.product.created/updated/archived.v1 -> variant labels, minimum levels, active flag."""

    uow: UowFactory

    def __call__(self, envelope: dict[str, Any]) -> None:
        shop_id = UUID(envelope["shopid"])
        product_id = UUID(envelope["subject"])
        data = envelope["data"]
        with self.uow(shop_id) as uow:
            if uow.inbox_seen(envelope["id"], CONSUMER):
                return
            if envelope["type"] == "catalog.product.archived.v1":
                for variant_id in data["variant_ids"]:
                    ref = uow.variants.get(UUID(variant_id))
                    if ref:
                        ref.active = False
                        uow.variants.upsert(ref)
            else:
                product_active = data.get("active", True)
                category_id = UUID(data["category_id"]) if data.get("category_id") else None
                for v in data["variants"]:
                    variant_id = UUID(v["variant_id"])
                    attrs = " ".join(v.get("attributes", {}).values())
                    label = f"{data['name']} {attrs}".strip()
                    uow.variants.upsert(
                        VariantRef(
                            variant_id,
                            shop_id,
                            product_id,
                            label,
                            int(v["min_stock"]),
                            bool(v["active"]) and product_active,
                            category_id,
                        )
                    )
                    for item in uow.stock.for_variant(variant_id):
                        if (item.min_level, item.label, item.category_id) != (
                            int(v["min_stock"]),
                            label,
                            category_id,
                        ):
                            item.label, item.category_id = label, category_id
                            item.set_min_level(int(v["min_stock"]))
                            uow.stock.save(item)
            uow.mark_inbox(envelope["id"], CONSUMER, envelope["type"])
            uow.commit()


@dataclass(frozen=True)
class OnOpeningStock:
    """catalog.product.opening-stock.v1 (a catalogue import) -> stock on hand and purchase cost.

    Applied in the default location, and only to a variant that never had a stock movement: importing the
    same file again, or a file listing products already in stock, never adds the stock twice. A cost without a
    quantity is kept as the item's average cost when it has none yet."""

    uow: UowFactory
    clock: Clock

    def __call__(self, envelope: dict[str, Any]) -> None:
        shop_id = UUID(envelope["shopid"])
        with self.uow(shop_id) as uow:
            if uow.inbox_seen(envelope["id"], CONSUMER):
                return
            location = _default_location(uow, shop_id)
            for line in envelope["data"].get("lines", []):
                variant_id = UUID(line["variant_id"])
                if uow.movements.search(variant_id=variant_id, after=None, limit=1):
                    continue
                cost = (
                    Money(int(line["unit_cost"]["amount"]), Currency(line["unit_cost"]["currency"]))
                    if (line.get("unit_cost"))
                    else None
                )
                quantity = int(line["quantity"] or 0)
                item, is_new = _stock_item(uow, shop_id, variant_id, location.id)
                if quantity > 0:
                    movement = item.apply(
                        quantity,
                        MovementReason.OPENING,
                        now=self.clock.now(),
                        unit_cost=cost,
                        reference="import",
                    )
                    uow.movements.add(movement)
                elif cost is not None and item.avg_cost is None:
                    item.avg_cost = cost
                    item.announce("opening")
                else:
                    continue
                uow.stock.add(item) if is_new else uow.stock.save(item)
            uow.mark_inbox(envelope["id"], CONSUMER, envelope["type"])
            uow.commit()
