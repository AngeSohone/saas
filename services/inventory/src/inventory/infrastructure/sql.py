from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from gnango_db.uow import SqlUnitOfWork, TrackingRepository
from gnango_kernel.errors import VersionConflict
from gnango_kernel.money import Currency, Money
from sqlalchemy import Engine, func
from sqlmodel import Session, col, select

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
    SupplyLine,
    SupplyStatus,
    VariantRef,
)
from inventory.infrastructure.operations_sql import SqlCounts, SqlReservations, SqlTransfers
from inventory.infrastructure.tables import (
    LocationRow,
    ShopSettingsRow,
    StockItemRow,
    StockMovementRow,
    SupplyRow,
    VariantRefRow,
)


def _money(amount: int | None, currency: str | None) -> Money | None:
    return None if amount is None or currency is None else Money(amount, Currency(currency))


def _lock(session: Session, table: Any, item_id: UUID, version: int) -> Any:
    row = session.get(table, item_id, with_for_update=True, populate_existing=True)
    if row is None or row.version != version:
        raise VersionConflict("resource was modified by someone else")
    return row


class SqlLocations(TrackingRepository):
    def __init__(self, s: Session) -> None:
        super().__init__()
        self._s = s

    @staticmethod
    def _of(r: LocationRow) -> Location:
        return Location(id=r.id, shop_id=r.shop_id, name=r.name, is_default=r.is_default, version=r.version)

    def get(self, location_id: UUID) -> Location | None:
        row = self._s.get(LocationRow, location_id)
        return self._of(row) if row else None

    def default(self) -> Location | None:
        row = self._s.exec(select(LocationRow).where(LocationRow.is_default == True)).first()  # noqa: E712
        return self._of(row) if row else None

    def all(self) -> list[Location]:
        return [self._of(r) for r in self._s.exec(select(LocationRow)).all()]

    def add(self, location: Location) -> None:
        self._s.add(
            LocationRow(
                id=location.id, shop_id=location.shop_id, name=location.name, is_default=location.is_default
            )
        )
        self._s.flush()


def _stock(r: StockItemRow) -> StockItem:
    return StockItem(
        id=r.id,
        shop_id=r.shop_id,
        variant_id=r.variant_id,
        location_id=r.location_id,
        label=r.label,
        on_hand=r.on_hand,
        reserved=r.reserved,
        avg_cost=_money(r.avg_cost_amount, r.avg_cost_currency),
        min_level=r.min_level,
        version=r.version,
        category_id=r.category_id,
    )


class SqlStock(TrackingRepository):
    def __init__(self, s: Session) -> None:
        super().__init__()
        self._s = s

    def get(self, variant_id: UUID, location_id: UUID, *, for_update: bool = False) -> StockItem | None:
        stmt = select(StockItemRow).where(
            StockItemRow.variant_id == variant_id, StockItemRow.location_id == location_id
        )
        if for_update:
            stmt = stmt.with_for_update()
        row = self._s.exec(stmt).first()
        return self._track(_stock(row)) if row else None

    def for_variant(self, variant_id: UUID) -> list[StockItem]:
        rows = self._s.exec(select(StockItemRow).where(StockItemRow.variant_id == variant_id)).all()
        return [self._track(_stock(r)) for r in rows]

    def add(self, item: StockItem) -> None:
        row = StockItemRow(
            id=item.id, shop_id=item.shop_id, variant_id=item.variant_id, location_id=item.location_id
        )
        self._write(row, item)
        self._track(item)

    def save(self, item: StockItem) -> None:
        row = _lock(self._s, StockItemRow, item.id, item.version)
        item.version += 1
        self._write(row, item)
        self._track(item)

    def _write(self, row: StockItemRow, item: StockItem) -> None:
        row.label, row.on_hand, row.reserved, row.min_level, row.category_id = (
            item.label,
            item.on_hand,
            item.reserved,
            item.min_level,
            item.category_id,
        )
        row.avg_cost_amount = item.avg_cost.amount_minor if item.avg_cost else None
        row.avg_cost_currency = item.avg_cost.currency.value if item.avg_cost else None
        row.version = item.version
        self._s.add(row)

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
        stmt = _filtered(select(StockItemRow), location_id, low_only)
        if variant_ids is not None:
            stmt = stmt.where(col(StockItemRow.variant_id).in_(variant_ids))
        if category == UNCATEGORIZED:
            stmt = stmt.where(col(StockItemRow.category_id).is_(None))
        elif category is not None:
            stmt = stmt.where(StockItemRow.category_id == category)
        if after:
            stmt = stmt.where(StockItemRow.id > after)
        return [_stock(r) for r in self._s.exec(stmt.order_by(StockItemRow.id).limit(limit)).all()]

    def by_category(self, *, location_id: UUID | None, low_only: bool) -> list[CategoryStock]:
        on_hand = func.greatest(StockItemRow.on_hand, 0)
        stmt = _filtered(
            select(  # type: ignore[call-overload]  # sqlmodel types select() up to 4 columns
                col(StockItemRow.category_id),
                func.count(),
                func.coalesce(func.sum(on_hand), 0),
                func.sum(on_hand * StockItemRow.avg_cost_amount),
                func.max(StockItemRow.avg_cost_currency),
            ),
            location_id,
            low_only,
        ).group_by(StockItemRow.category_id)
        return [
            CategoryStock(
                category_id,
                int(lines),
                int(units),
                _money(int(value) if value is not None else None, currency),
            )
            for category_id, lines, units, value, currency in self._s.exec(stmt).all()
        ]

    def by_location(self) -> list[LocationValue]:
        on_hand = func.greatest(StockItemRow.on_hand, 0)
        stmt = select(  # type: ignore[call-overload]  # sqlmodel types select() up to 4 columns
            col(StockItemRow.location_id),
            func.count(),
            func.coalesce(func.sum(on_hand), 0),
            func.coalesce(func.sum(StockItemRow.reserved), 0),
            func.sum(on_hand * StockItemRow.avg_cost_amount),
            func.max(StockItemRow.avg_cost_currency),
        ).group_by(StockItemRow.location_id)
        return [
            LocationValue(
                location_id,
                int(lines),
                int(units),
                int(reserved),
                _money(int(value) if value is not None else None, currency),
            )
            for location_id, lines, units, reserved, value, currency in self._s.exec(stmt).all()
        ]

    def at_location(self, location_id: UUID, category: CategoryFilter = None) -> list[StockItem]:
        stmt = select(StockItemRow).where(StockItemRow.location_id == location_id)
        if category == UNCATEGORIZED:
            stmt = stmt.where(col(StockItemRow.category_id).is_(None))
        elif category is not None:
            stmt = stmt.where(StockItemRow.category_id == category)
        return [_stock(r) for r in self._s.exec(stmt).all()]


def _filtered(stmt: Any, location_id: UUID | None, low_only: bool) -> Any:
    if location_id:
        stmt = stmt.where(StockItemRow.location_id == location_id)
    if low_only:
        stmt = stmt.where(
            StockItemRow.min_level > 0,
            StockItemRow.on_hand - StockItemRow.reserved <= StockItemRow.min_level,
        )
    return stmt


class SqlMovements:
    def __init__(self, s: Session) -> None:
        self._s = s

    def add(self, m: StockMovement) -> None:
        self._s.add(
            StockMovementRow(
                id=m.id,
                shop_id=m.shop_id,
                variant_id=m.variant_id,
                location_id=m.location_id,
                quantity=m.quantity,
                reason=m.reason.value,
                on_hand_after=m.on_hand_after,
                occurred_at=m.occurred_at,
                unit_cost_amount=m.unit_cost.amount_minor if m.unit_cost else None,
                unit_cost_currency=m.unit_cost.currency.value if m.unit_cost else None,
                reference=m.reference,
                note=m.note,
                actor_id=m.actor_id,
                provider_id=m.provider_id,
            )
        )

    def search(self, *, variant_id: UUID | None, after: UUID | None, limit: int) -> list[StockMovement]:
        stmt = select(StockMovementRow)
        if variant_id:
            stmt = stmt.where(StockMovementRow.variant_id == variant_id)
        if after:
            stmt = stmt.where(StockMovementRow.id < after)
        rows = self._s.exec(stmt.order_by(col(StockMovementRow.id).desc()).limit(limit)).all()
        return [
            StockMovement(
                id=r.id,
                shop_id=r.shop_id,
                variant_id=r.variant_id,
                location_id=r.location_id,
                quantity=r.quantity,
                reason=MovementReason(r.reason),
                on_hand_after=r.on_hand_after,
                occurred_at=r.occurred_at,
                unit_cost=_money(r.unit_cost_amount, r.unit_cost_currency),
                reference=r.reference,
                note=r.note,
                actor_id=r.actor_id,
                provider_id=r.provider_id,
            )
            for r in rows
        ]

    def provenance(self, variant_id: UUID) -> list[Provenance]:
        received = (StockMovementRow.variant_id == variant_id) & (
            StockMovementRow.reason == MovementReason.SUPPLY.value
        )
        totals = self._s.exec(
            select(
                StockMovementRow.provider_id,
                func.sum(StockMovementRow.quantity),
                func.count(),
                func.min(StockMovementRow.occurred_at),
                func.max(StockMovementRow.occurred_at),
            )
            .where(received)
            .group_by(col(StockMovementRow.provider_id))
        ).all()
        latest = {  # most recent reception per provider (DISTINCT ON), for its landed unit cost
            r.provider_id: r
            for r in self._s.exec(
                select(StockMovementRow)
                .where(received)
                .distinct(col(StockMovementRow.provider_id))
                .order_by(
                    col(StockMovementRow.provider_id),
                    col(StockMovementRow.occurred_at).desc(),
                    col(StockMovementRow.id).desc(),
                )
            ).all()
        }
        result = [
            Provenance(
                provider_id=provider_id,
                quantity_received=int(quantity),
                receptions=int(count),
                first_received_at=first,
                last_received_at=last,
                last_unit_cost=_money(
                    latest[provider_id].unit_cost_amount, latest[provider_id].unit_cost_currency
                ),
            )
            for provider_id, quantity, count, first, last in totals
        ]
        return sorted(result, key=lambda p: p.last_received_at, reverse=True)


def _supply(r: SupplyRow) -> Supply:
    currency = Currency(r.currency)
    lines = [
        SupplyLine(
            UUID(ln["id"]),
            UUID(ln["variant_id"]),
            ln["label"],
            int(ln["quantity_ordered"]),
            Money(int(ln["unit_cost"]), currency),
            int(ln["quantity_received"]),
            int(ln.get("quantity_returned") or 0),
        )
        for ln in r.lines
    ]
    return Supply(
        id=r.id,
        shop_id=r.shop_id,
        currency=currency,
        lines=lines,
        fees=Money(r.fees_amount, currency),
        discount=Money(r.discount_amount, currency),
        provider_id=r.provider_id,
        reference=r.reference,
        notes=r.notes,
        status=SupplyStatus(r.status),
        location_id=r.location_id,
        received_at=r.received_at,
        version=r.version,
    )


class SqlSupplies(TrackingRepository):
    def __init__(self, s: Session) -> None:
        super().__init__()
        self._s = s

    def get(self, supply_id: UUID, *, for_update: bool = False) -> Supply | None:
        row = self._s.get(SupplyRow, supply_id, with_for_update=for_update)
        return self._track(_supply(row)) if row else None

    def add(self, supply: Supply) -> None:
        row = SupplyRow(
            id=supply.id, shop_id=supply.shop_id, currency=supply.currency.value, status=supply.status.value
        )
        self._write(row, supply)
        self._track(supply)

    def save(self, supply: Supply) -> None:
        row = _lock(self._s, SupplyRow, supply.id, supply.version)
        supply.version += 1
        self._write(row, supply)
        self._track(supply)

    def _write(self, row: SupplyRow, s: Supply) -> None:
        row.provider_id, row.reference, row.notes, row.status = (
            s.provider_id,
            s.reference,
            s.notes,
            s.status.value,
        )
        row.lines = [
            {
                "id": str(ln.id),
                "variant_id": str(ln.variant_id),
                "label": ln.label,
                "quantity_ordered": ln.quantity_ordered,
                "quantity_received": ln.quantity_received,
                "quantity_returned": ln.quantity_returned,
                "unit_cost": ln.unit_cost.amount_minor,
            }
            for ln in s.lines
        ]
        row.fees_amount, row.discount_amount = s.fees.amount_minor, s.discount.amount_minor
        row.location_id, row.received_at, row.version = s.location_id, s.received_at, s.version
        self._s.add(row)

    def received_between(self, start: datetime, end: datetime) -> list[Supply]:
        stmt = select(SupplyRow).where(col(SupplyRow.received_at) >= start, col(SupplyRow.received_at) < end)
        return [_supply(r) for r in self._s.exec(stmt.order_by(col(SupplyRow.received_at))).all()]

    def search(
        self, *, status: SupplyStatus | None, provider_id: UUID | None, after: UUID | None, limit: int
    ) -> list[Supply]:
        stmt = select(SupplyRow)
        if status:
            stmt = stmt.where(SupplyRow.status == status.value)
        if provider_id:
            stmt = stmt.where(SupplyRow.provider_id == provider_id)
        if after:
            stmt = stmt.where(SupplyRow.id < after)
        return [_supply(r) for r in self._s.exec(stmt.order_by(col(SupplyRow.id).desc()).limit(limit)).all()]


class SqlVariants:
    def __init__(self, s: Session) -> None:
        self._s = s

    def get(self, variant_id: UUID) -> VariantRef | None:
        r = self._s.get(VariantRefRow, variant_id)
        return (
            VariantRef(r.variant_id, r.shop_id, r.product_id, r.label, r.min_stock, r.active, r.category_id)
            if r
            else None
        )

    def upsert(self, ref: VariantRef) -> None:
        row = self._s.get(VariantRefRow, ref.variant_id) or VariantRefRow(
            variant_id=ref.variant_id, shop_id=ref.shop_id, product_id=ref.product_id, label=ref.label
        )
        row.product_id, row.label, row.min_stock, row.active, row.category_id = (
            ref.product_id,
            ref.label[:250],
            ref.min_stock,
            ref.active,
            ref.category_id,
        )
        self._s.add(row)


class SqlSettings:
    def __init__(self, s: Session) -> None:
        self._s = s

    def get(self, shop_id: UUID) -> ShopSettings | None:
        r = self._s.get(ShopSettingsRow, shop_id)
        return ShopSettings(r.shop_id, Currency(r.currency), r.allow_negative_stock) if r else None

    def upsert(self, settings: ShopSettings) -> None:
        row = self._s.get(ShopSettingsRow, settings.shop_id) or ShopSettingsRow(
            shop_id=settings.shop_id, currency=settings.currency.value
        )
        row.currency, row.allow_negative_stock = settings.currency.value, settings.allow_negative_stock
        self._s.add(row)


class SqlInventoryUow(SqlUnitOfWork):
    def _repositories(self, session: Session) -> list[TrackingRepository]:
        self.locations, self.stock, self.movements = (
            SqlLocations(session),
            SqlStock(session),
            SqlMovements(session),
        )
        self.supplies, self.variants = SqlSupplies(session), SqlVariants(session)
        self.shop_settings = SqlSettings(session)
        self.reservations, self.counts = SqlReservations(session), SqlCounts(session)
        self.transfers = SqlTransfers(session)
        return [self.stock, self.supplies, self.reservations, self.counts, self.transfers]


def shops_with_stock(engine: Engine) -> list[UUID]:
    """Every shop that has stock lines (system session: across tenants, for operations commands)."""
    from gnango_db.base import open_session

    with open_session(engine, system=True) as s:
        return list(s.exec(select(StockItemRow.shop_id).distinct()).all())


def sql_uow_factory(engine: Engine):  # type: ignore[no-untyped-def]
    def factory(shop_id: UUID | None = None, *, system: bool = False) -> SqlInventoryUow:
        return SqlInventoryUow(engine, "inventory", shop_id, system=system)

    return factory
