from __future__ import annotations

from datetime import datetime
from uuid import UUID

from gnango_kernel.money import Currency
from gnango_kernel.permissions import Actor, Permission
from gnango_web.schemas import MoneyModel
from pydantic import BaseModel, ConfigDict, Field

from inventory.application.ports import Provenance
from inventory.domain.model import (
    Location,
    MovementReason,
    StockItem,
    StockMovement,
    Supply,
    SupplyLine,
    SupplyLineSpec,
    SupplyStatus,
)


class LocationIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)


class LocationOut(BaseModel):
    id: UUID
    name: str
    is_default: bool
    version: int

    @classmethod
    def of(cls, loc: Location) -> LocationOut:
        return cls(id=loc.id, name=loc.name, is_default=loc.is_default, version=loc.version)


class StockByCategoryOut(BaseModel):
    category_id: UUID | None = Field(description="Product category; null for products without one")
    lines: int = Field(description="Stock lines (one per variant and location)")
    on_hand: int = Field(description="Units on hand (negative stock counts as 0)")
    value: MoneyModel | None = Field(description="Cost value; null without catalog.cost.read or cost")


class StockItemOut(BaseModel):
    id: UUID
    variant_id: UUID
    location_id: UUID
    category_id: UUID | None
    label: str
    on_hand: int
    reserved: int
    available: int
    min_level: int
    low: bool
    avg_cost: MoneyModel | None = Field(description="Weighted-average cost; null without catalog.cost.read")
    value: MoneyModel | None
    version: int

    @classmethod
    def of(cls, item: StockItem, actor: Actor) -> StockItemOut:
        costs = actor.can(Permission.COST_READ)
        return cls(
            id=item.id,
            variant_id=item.variant_id,
            location_id=item.location_id,
            category_id=item.category_id,
            label=item.label,
            on_hand=item.on_hand,
            reserved=item.reserved,
            available=item.available,
            min_level=item.min_level,
            low=item.is_low(),
            avg_cost=MoneyModel.of(item.avg_cost) if costs else None,
            value=MoneyModel.of(item.value()) if costs else None,
            version=item.version,
        )


class AvailabilityOut(BaseModel):
    variant_id: UUID
    on_hand: int
    available: int
    locations: list[StockItemOut]


class MovementOut(BaseModel):
    id: UUID
    variant_id: UUID
    location_id: UUID
    quantity: int
    reason: MovementReason
    on_hand_after: int
    occurred_at: datetime
    unit_cost: MoneyModel | None
    reference: str | None
    note: str | None
    actor_id: UUID | None
    provider_id: UUID | None = Field(description="Provider of the supply, for receptions")

    @classmethod
    def of(cls, m: StockMovement, actor: Actor) -> MovementOut:
        return cls(
            id=m.id,
            variant_id=m.variant_id,
            location_id=m.location_id,
            quantity=m.quantity,
            reason=m.reason,
            on_hand_after=m.on_hand_after,
            occurred_at=m.occurred_at,
            unit_cost=MoneyModel.of(m.unit_cost) if actor.can(Permission.COST_READ) else None,
            reference=m.reference,
            note=m.note,
            actor_id=m.actor_id,
            provider_id=m.provider_id,
        )


class ProvenanceOut(BaseModel):
    provider_id: UUID | None = Field(description="null: supplies recorded without a provider")
    quantity_received: int
    receptions: int
    first_received_at: datetime
    last_received_at: datetime
    last_unit_cost: MoneyModel | None = Field(description="Landed cost of the last delivery; owners only")

    @classmethod
    def of(cls, p: Provenance, actor: Actor) -> ProvenanceOut:
        return cls(
            provider_id=p.provider_id,
            quantity_received=p.quantity_received,
            receptions=p.receptions,
            first_received_at=p.first_received_at,
            last_received_at=p.last_received_at,
            last_unit_cost=MoneyModel.of(p.last_unit_cost) if actor.can(Permission.COST_READ) else None,
        )


class AdjustmentIn(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "variant_id": "0193a0e4-0000-7000-8000-000000000001",
                "quantity": -2,
                "reason": "loss",
                "note": "cassé",
            }
        }
    )

    variant_id: UUID
    quantity: int = Field(description="Positive adds stock, negative removes it; never zero")
    reason: MovementReason = MovementReason.ADJUSTMENT
    location_id: UUID | None = None
    note: str | None = Field(default=None, max_length=500)
    unit_cost: MoneyModel | None = None


class AdjustmentOut(BaseModel):
    item: StockItemOut
    movement: MovementOut


class SupplyLineIn(BaseModel):
    variant_id: UUID
    quantity: int = Field(gt=0)
    unit_cost: MoneyModel
    label: str = Field(default="", max_length=160)

    def to_spec(self) -> SupplyLineSpec:
        return SupplyLineSpec(self.variant_id, self.quantity, self.unit_cost.to_money(), self.label)


class SupplyIn(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "currency": "XOF",
                "provider_id": None,
                "reference": "BL-2026-118",
                "lines": [
                    {
                        "variant_id": "0193a0e4-0000-7000-8000-000000000001",
                        "quantity": 10,
                        "unit_cost": {"amount": 15000, "currency": "XOF"},
                    }
                ],
                "fees": {"amount": 5000, "currency": "XOF"},
            }
        }
    )

    currency: Currency
    lines: list[SupplyLineIn] = Field(min_length=1, max_length=500)
    provider_id: UUID | None = None
    fees: MoneyModel | None = Field(default=None, description="Transport, customs...: spread over the lines")
    discount: MoneyModel | None = None
    reference: str | None = Field(default=None, max_length=80)
    notes: str | None = Field(default=None, max_length=1000)


class SupplyPatchIn(BaseModel):
    lines: list[SupplyLineIn] | None = Field(default=None, min_length=1, max_length=500)
    provider_id: UUID | None = None
    fees: MoneyModel | None = None
    discount: MoneyModel | None = None
    reference: str | None = Field(default=None, max_length=80)
    notes: str | None = Field(default=None, max_length=1000)


class ReceiveLineIn(BaseModel):
    line_id: UUID
    quantity: int = Field(ge=0)


class ReceiveIn(BaseModel):
    location_id: UUID | None = None
    lines: list[ReceiveLineIn] | None = Field(
        default=None, description="Omit to receive everything remaining"
    )


class SupplyLineOut(BaseModel):
    id: UUID
    variant_id: UUID
    label: str
    quantity_ordered: int
    quantity_received: int
    quantity_returned: int = Field(description="Sent back to the provider")
    remaining: int
    unit_cost: MoneyModel

    @classmethod
    def of(cls, ln: SupplyLine) -> SupplyLineOut:
        return cls(
            id=ln.id,
            variant_id=ln.variant_id,
            label=ln.label,
            quantity_ordered=ln.quantity_ordered,
            quantity_received=ln.quantity_received,
            quantity_returned=ln.quantity_returned,
            remaining=ln.remaining,
            unit_cost=MoneyModel.of(ln.unit_cost),
        )  # type: ignore[arg-type]


class SupplyOut(BaseModel):
    id: UUID
    status: SupplyStatus
    currency: Currency
    provider_id: UUID | None
    reference: str | None
    notes: str | None
    lines: list[SupplyLineOut]
    subtotal: MoneyModel
    fees: MoneyModel
    discount: MoneyModel
    total: MoneyModel
    location_id: UUID | None
    received_at: datetime | None
    version: int

    @classmethod
    def of(cls, s: Supply) -> SupplyOut:
        m = MoneyModel.of
        return cls(
            id=s.id,
            status=s.status,
            currency=s.currency,
            provider_id=s.provider_id,
            reference=s.reference,
            notes=s.notes,
            lines=[SupplyLineOut.of(ln) for ln in s.lines],
            subtotal=m(s.subtotal),
            fees=m(s.fees),
            discount=m(s.discount),
            total=m(s.total),
            location_id=s.location_id,
            received_at=s.received_at,
            version=s.version,
        )  # type: ignore[arg-type]


class ReceptionOut(BaseModel):
    supply: SupplyOut
    stock: list[StockItemOut]


class MonthlySpendingOut(BaseModel):
    month: str = Field(description="YYYY-MM, the month the supplies were received")
    supplies: int
    total: MoneyModel = Field(
        description="Cost of the supplies received that month (fees and discount included)"
    )
