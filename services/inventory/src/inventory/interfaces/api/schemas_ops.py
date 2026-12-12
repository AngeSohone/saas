"""API models of reservations, inventory counts, transfers, supplier returns and valuation."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from gnango_kernel.money import Money
from gnango_kernel.permissions import Actor, Permission
from gnango_web.schemas import MoneyModel
from pydantic import BaseModel, Field

from inventory.application.operations import Valuation
from inventory.domain.operations import (
    CountStatus,
    Reservation,
    ReservationStatus,
    StockCount,
    Transfer,
)


def _cost(money: Money | None, actor: Actor) -> MoneyModel | None:
    return MoneyModel.of(money) if money is not None and actor.can(Permission.COST_READ) else None


# --- reservations ----------------------------------------------------------------------------------------
class ReservationLineIn(BaseModel):
    variant_id: UUID
    quantity: int = Field(gt=0, le=100_000)


class ReservationIn(BaseModel):
    reference: str = Field(min_length=1, max_length=100, description="The order: retrying returns the same")
    lines: list[ReservationLineIn] = Field(min_length=1, max_length=500)
    location_id: UUID | None = Field(default=None, description="Default: the shop's main location")
    hold_minutes: int = Field(default=30, ge=1, le=10_080, description="Released automatically after")


class ReservationLineOut(BaseModel):
    variant_id: UUID
    location_id: UUID
    quantity: int


class ReservationOut(BaseModel):
    id: UUID
    reference: str
    status: ReservationStatus
    lines: list[ReservationLineOut]
    created_at: datetime
    expires_at: datetime
    version: int

    @classmethod
    def of(cls, r: Reservation) -> ReservationOut:
        return cls(
            id=r.id,
            reference=r.reference,
            status=r.status,
            lines=[
                ReservationLineOut(variant_id=x.variant_id, location_id=x.location_id, quantity=x.quantity)
                for x in r.lines
            ],
            created_at=r.created_at,
            expires_at=r.expires_at,
            version=r.version,
        )


# --- transfers -------------------------------------------------------------------------------------------
class TransferLineIn(BaseModel):
    variant_id: UUID
    quantity: int = Field(gt=0, le=1_000_000)


class TransferIn(BaseModel):
    from_location_id: UUID
    to_location_id: UUID
    lines: list[TransferLineIn] = Field(min_length=1, max_length=500)
    note: str | None = Field(default=None, max_length=500)


class TransferLineOut(BaseModel):
    variant_id: UUID
    label: str
    quantity: int
    unit_cost: MoneyModel | None = Field(description="Average cost moved; null without catalog.cost.read")


class TransferOut(BaseModel):
    id: UUID
    from_location_id: UUID
    to_location_id: UUID
    lines: list[TransferLineOut]
    units: int
    occurred_at: datetime
    by: UUID
    note: str | None
    version: int

    @classmethod
    def of(cls, t: Transfer, actor: Actor) -> TransferOut:
        return cls(
            id=t.id,
            from_location_id=t.from_location_id,
            to_location_id=t.to_location_id,
            lines=[
                TransferLineOut(
                    variant_id=x.variant_id,
                    label=x.label,
                    quantity=x.quantity,
                    unit_cost=_cost(x.unit_cost, actor),
                )
                for x in t.lines
            ],
            units=sum(x.quantity for x in t.lines),
            occurred_at=t.occurred_at,
            by=t.by,
            note=t.note,
            version=t.version,
        )


# --- counts ----------------------------------------------------------------------------------------------
class CountIn(BaseModel):
    location_id: UUID | None = Field(default=None, description="Default: the shop's main location")
    category_id: str | None = Field(default=None, description="A category id, `none`, or omitted for all")
    name: str = Field(default="", max_length=80)


class CountedIn(BaseModel):
    variant_id: UUID
    counted: int | None = Field(ge=0, le=1_000_000, description="null clears the line")


class CountEntriesIn(BaseModel):
    lines: list[CountedIn] = Field(min_length=1, max_length=500)


class CountLineOut(BaseModel):
    variant_id: UUID
    label: str
    expected: int
    counted: int | None
    difference: int | None
    difference_value: MoneyModel | None = Field(description="Difference x average cost; owners only")


class CountOut(BaseModel):
    id: UUID
    location_id: UUID
    name: str
    category_id: UUID | None
    status: CountStatus
    lines: list[CountLineOut]
    counted_lines: int
    total_lines: int
    differences: int
    difference_value: MoneyModel | None
    created_at: datetime
    created_by: UUID
    validated_at: datetime | None
    version: int

    @classmethod
    def of(cls, c: StockCount, actor: Actor, *, with_lines: bool = True) -> CountOut:
        lines = []
        total: Money | None = None
        for x in c.lines:
            value = x.unit_cost.times(x.difference) if x.unit_cost and x.difference else None
            if value is not None:
                total = value if total is None else total + value
            lines.append(
                CountLineOut(
                    variant_id=x.variant_id,
                    label=x.label,
                    expected=x.expected,
                    counted=x.counted,
                    difference=x.difference,
                    difference_value=_cost(value, actor),
                )
            )
        return cls(
            id=c.id,
            location_id=c.location_id,
            name=c.name,
            category_id=c.category_id,
            status=c.status,
            lines=lines if with_lines else [],
            counted_lines=sum(1 for x in c.lines if x.counted is not None),
            total_lines=len(c.lines),
            differences=len(c.differences()),
            difference_value=_cost(total, actor),
            created_at=c.created_at,
            created_by=c.created_by,
            validated_at=c.validated_at,
            version=c.version,
        )


# --- supplier returns ------------------------------------------------------------------------------------
class ReturnLineIn(BaseModel):
    line_id: UUID
    quantity: int = Field(ge=0)


class SupplyReturnIn(BaseModel):
    lines: list[ReturnLineIn] = Field(min_length=1, max_length=500)
    reason: str | None = Field(default=None, max_length=300, description="Shown on the movements")


# --- valuation -------------------------------------------------------------------------------------------
class LocationValueOut(BaseModel):
    location_id: UUID
    lines: int
    on_hand: int
    reserved: int
    value: MoneyModel | None


class CategoryValueOut(BaseModel):
    category_id: UUID | None
    lines: int
    on_hand: int
    value: MoneyModel | None


class ValuationOut(BaseModel):
    units: int
    reserved: int
    lines: int
    value: MoneyModel | None = Field(description="Cost value of the stock; null without catalog.cost.read")
    by_location: list[LocationValueOut]
    by_category: list[CategoryValueOut]

    @classmethod
    def of(cls, v: Valuation, actor: Actor) -> ValuationOut:
        return cls(
            units=v.units,
            reserved=v.reserved,
            lines=v.lines,
            value=_cost(v.value, actor),
            by_location=[
                LocationValueOut(
                    location_id=x.location_id,
                    lines=x.lines,
                    on_hand=x.on_hand,
                    reserved=x.reserved,
                    value=_cost(x.value, actor),
                )
                for x in v.by_location
            ],
            by_category=[
                CategoryValueOut(
                    category_id=x.category_id, lines=x.lines, on_hand=x.on_hand, value=_cost(x.value, actor)
                )
                for x in v.by_category
            ],
        )
