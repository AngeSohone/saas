"""SQL repositories of reservations, stock counts and transfers."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from gnango_db.uow import TrackingRepository
from gnango_kernel.errors import VersionConflict
from gnango_kernel.money import Currency, Money
from sqlmodel import Session, col, select

from inventory.domain.operations import (
    CountLine,
    CountStatus,
    Reservation,
    ReservationLine,
    ReservationStatus,
    StockCount,
    Transfer,
    TransferLine,
)
from inventory.infrastructure.tables import ReservationRow, StockCountRow, TransferRow


def _money(d: dict[str, Any] | None) -> Money | None:
    return Money(int(d["amount"]), Currency(d["currency"])) if d else None


def _locked(session: Session, table: Any, item_id: UUID, version: int) -> Any:
    row = session.get(table, item_id, with_for_update=True, populate_existing=True)
    if row is None or row.version != version:
        raise VersionConflict("resource was modified by someone else")
    return row


# --- reservations ----------------------------------------------------------------------------------------
def _reservation(r: ReservationRow) -> Reservation:
    return Reservation(
        id=r.id,
        shop_id=r.shop_id,
        reference=r.reference,
        lines=[
            ReservationLine(UUID(x["variant_id"]), UUID(x["location_id"]), int(x["quantity"]))
            for x in r.lines
        ],
        created_at=r.created_at,
        expires_at=r.expires_at,
        status=ReservationStatus(r.status),
        version=r.version,
    )


class SqlReservations(TrackingRepository):
    def __init__(self, s: Session) -> None:
        super().__init__()
        self._s = s

    def get(self, reservation_id: UUID, *, for_update: bool = False) -> Reservation | None:
        row = self._s.get(ReservationRow, reservation_id, with_for_update=for_update)
        return self._track(_reservation(row)) if row else None

    def by_reference(self, reference: str) -> Reservation | None:
        row = self._s.exec(select(ReservationRow).where(ReservationRow.reference == reference)).first()
        return self._track(_reservation(row)) if row else None

    def add(self, r: Reservation) -> None:
        self._write(
            ReservationRow(
                id=r.id,
                shop_id=r.shop_id,
                reference=r.reference,
                status=r.status.value,
                created_at=r.created_at,
                expires_at=r.expires_at,
            ),
            r,
        )
        self._track(r)

    def save(self, r: Reservation) -> None:
        row = _locked(self._s, ReservationRow, r.id, r.version)
        r.version += 1
        self._write(row, r)
        self._track(r)

    def _write(self, row: ReservationRow, r: Reservation) -> None:
        row.lines = [
            {"variant_id": str(x.variant_id), "location_id": str(x.location_id), "quantity": x.quantity}
            for x in r.lines
        ]
        row.status, row.version, row.expires_at = r.status.value, r.version, r.expires_at
        self._s.add(row)

    def expired(self, now: datetime, limit: int) -> list[Reservation]:
        stmt = (
            select(ReservationRow)
            .where(ReservationRow.status == ReservationStatus.ACTIVE.value, ReservationRow.expires_at <= now)
            .order_by(col(ReservationRow.expires_at))
            .limit(limit)
        )
        return [_reservation(r) for r in self._s.exec(stmt).all()]


# --- counts ----------------------------------------------------------------------------------------------
def _count(r: StockCountRow) -> StockCount:
    return StockCount(
        id=r.id,
        shop_id=r.shop_id,
        location_id=r.location_id,
        lines=[
            CountLine(
                UUID(x["variant_id"]),
                x["label"],
                int(x["expected"]),
                _money(x.get("unit_cost")),
                x.get("counted"),
            )
            for x in r.lines
        ],
        created_at=r.created_at,
        created_by=r.created_by,
        name=r.name,
        category_id=r.category_id,
        status=CountStatus(r.status),
        validated_at=r.validated_at,
        validated_by=r.validated_by,
        version=r.version,
    )


class SqlCounts(TrackingRepository):
    def __init__(self, s: Session) -> None:
        super().__init__()
        self._s = s

    def get(self, count_id: UUID, *, for_update: bool = False) -> StockCount | None:
        row = self._s.get(StockCountRow, count_id, with_for_update=for_update)
        return self._track(_count(row)) if row else None

    def add(self, c: StockCount) -> None:
        self._write(
            StockCountRow(
                id=c.id,
                shop_id=c.shop_id,
                location_id=c.location_id,
                status=c.status.value,
                created_at=c.created_at,
                created_by=c.created_by,
            ),
            c,
        )
        self._track(c)

    def save(self, c: StockCount) -> None:
        row = _locked(self._s, StockCountRow, c.id, c.version)
        c.version += 1
        self._write(row, c)
        self._track(c)

    def _write(self, row: StockCountRow, c: StockCount) -> None:
        row.name, row.category_id, row.status = c.name, c.category_id, c.status.value
        row.lines = [
            {
                "variant_id": str(x.variant_id),
                "label": x.label,
                "expected": x.expected,
                "unit_cost": x.unit_cost.as_dict() if x.unit_cost else None,
                "counted": x.counted,
            }
            for x in c.lines
        ]
        row.validated_at, row.validated_by, row.version = c.validated_at, c.validated_by, c.version
        self._s.add(row)

    def search(self, *, status: CountStatus | None, after: UUID | None, limit: int) -> list[StockCount]:
        stmt = select(StockCountRow)
        if status:
            stmt = stmt.where(StockCountRow.status == status.value)
        if after:
            stmt = stmt.where(StockCountRow.id < after)
        rows = self._s.exec(stmt.order_by(col(StockCountRow.id).desc()).limit(limit)).all()
        return [_count(r) for r in rows]


# --- transfers -------------------------------------------------------------------------------------------
def _transfer(r: TransferRow) -> Transfer:
    return Transfer(
        id=r.id,
        shop_id=r.shop_id,
        from_location_id=r.from_location_id,
        to_location_id=r.to_location_id,
        lines=[
            TransferLine(UUID(x["variant_id"]), x["label"], int(x["quantity"]), _money(x.get("unit_cost")))
            for x in r.lines
        ],
        occurred_at=r.occurred_at,
        by=r.by,
        note=r.note,
        version=r.version,
    )


class SqlTransfers(TrackingRepository):
    def __init__(self, s: Session) -> None:
        super().__init__()
        self._s = s

    def add(self, t: Transfer) -> None:
        self._s.add(
            TransferRow(
                id=t.id,
                shop_id=t.shop_id,
                from_location_id=t.from_location_id,
                to_location_id=t.to_location_id,
                lines=[
                    {
                        "variant_id": str(x.variant_id),
                        "label": x.label,
                        "quantity": x.quantity,
                        "unit_cost": x.unit_cost.as_dict() if x.unit_cost else None,
                    }
                    for x in t.lines
                ],
                occurred_at=t.occurred_at,
                by=t.by,
                note=t.note,
            )
        )
        self._track(t)

    def search(self, *, after: UUID | None, limit: int) -> list[Transfer]:
        stmt = select(TransferRow)
        if after:
            stmt = stmt.where(TransferRow.id < after)
        return [
            _transfer(r) for r in self._s.exec(stmt.order_by(col(TransferRow.id).desc()).limit(limit)).all()
        ]
