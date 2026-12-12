from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from gnango_db.base import Timestamped
from gnango_messaging.tables import InboxMessage, OutboxMessage  # noqa: F401
from sqlalchemy import JSON, BigInteger, DateTime, UniqueConstraint
from sqlalchemy.orm import registry
from sqlmodel import Field, SQLModel


class Table(SQLModel, registry=registry()):
    """Own registry and metadata: services share no schema (and tests import several)."""


class ShopSettingsRow(Timestamped, Table, table=True):
    __tablename__ = "shop_settings"

    shop_id: UUID = Field(primary_key=True)
    currency: str = Field(max_length=3)
    allow_negative_stock: bool = False


class LocationRow(Timestamped, Table, table=True):
    __tablename__ = "locations"

    id: UUID = Field(primary_key=True)
    shop_id: UUID = Field(index=True)
    name: str = Field(max_length=80)
    is_default: bool = False
    version: int = 1


class VariantRefRow(Timestamped, Table, table=True):
    __tablename__ = "variant_refs"

    variant_id: UUID = Field(primary_key=True)
    shop_id: UUID = Field(index=True)
    product_id: UUID
    label: str = Field(max_length=250)
    min_stock: int = 0
    active: bool = True
    category_id: UUID | None = None


class StockItemRow(Timestamped, Table, table=True):
    __tablename__ = "stock_items"
    __table_args__ = (
        UniqueConstraint("shop_id", "variant_id", "location_id", name="uq_stock_variant_location"),
    )

    id: UUID = Field(primary_key=True)
    shop_id: UUID = Field(index=True)
    variant_id: UUID = Field(index=True)
    location_id: UUID = Field(foreign_key="locations.id")
    label: str = Field(default="", max_length=250)
    on_hand: int = 0
    reserved: int = 0
    avg_cost_amount: int | None = Field(default=None, sa_type=BigInteger)
    avg_cost_currency: str | None = Field(default=None, max_length=3)
    min_level: int = 0
    version: int = 1
    category_id: UUID | None = Field(default=None, index=True)


class StockMovementRow(Timestamped, Table, table=True):
    __tablename__ = "stock_movements"

    id: UUID = Field(primary_key=True)
    shop_id: UUID = Field(index=True)
    variant_id: UUID = Field(index=True)
    location_id: UUID
    quantity: int
    reason: str = Field(max_length=20)
    on_hand_after: int
    occurred_at: datetime = Field(sa_type=DateTime(timezone=True))
    unit_cost_amount: int | None = Field(default=None, sa_type=BigInteger)
    unit_cost_currency: str | None = Field(default=None, max_length=3)
    reference: str | None = Field(default=None, max_length=100)
    note: str | None = Field(default=None, max_length=500)
    actor_id: UUID | None = None
    provider_id: UUID | None = None


class SupplyRow(Timestamped, Table, table=True):
    __tablename__ = "supplies"

    id: UUID = Field(primary_key=True)
    shop_id: UUID = Field(index=True)
    provider_id: UUID | None = Field(default=None, index=True)
    reference: str | None = Field(default=None, max_length=80)
    notes: str | None = None
    currency: str = Field(max_length=3)
    lines: list[dict[str, Any]] = Field(default_factory=list, sa_type=JSON)
    fees_amount: int = Field(default=0, sa_type=BigInteger)
    discount_amount: int = Field(default=0, sa_type=BigInteger)
    status: str = Field(max_length=20, index=True)
    location_id: UUID | None = None
    received_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))
    version: int = 1


class ReservationRow(Timestamped, Table, table=True):
    __tablename__ = "reservations"
    __table_args__ = (UniqueConstraint("shop_id", "reference", name="uq_reservation_reference"),)

    id: UUID = Field(primary_key=True)
    shop_id: UUID = Field(index=True)
    reference: str = Field(max_length=100)
    lines: list[dict[str, Any]] = Field(default_factory=list, sa_type=JSON)
    status: str = Field(max_length=20, index=True)
    created_at: datetime = Field(sa_type=DateTime(timezone=True))
    expires_at: datetime = Field(sa_type=DateTime(timezone=True), index=True)
    version: int = 1


class StockCountRow(Timestamped, Table, table=True):
    __tablename__ = "stock_counts"

    id: UUID = Field(primary_key=True)
    shop_id: UUID = Field(index=True)
    location_id: UUID
    name: str = Field(default="", max_length=80)
    category_id: UUID | None = None
    status: str = Field(max_length=20, index=True)
    lines: list[dict[str, Any]] = Field(default_factory=list, sa_type=JSON)
    created_at: datetime = Field(sa_type=DateTime(timezone=True))
    created_by: UUID
    validated_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))
    validated_by: UUID | None = None
    version: int = 1


class TransferRow(Timestamped, Table, table=True):
    __tablename__ = "transfers"

    id: UUID = Field(primary_key=True)
    shop_id: UUID = Field(index=True)
    from_location_id: UUID
    to_location_id: UUID
    lines: list[dict[str, Any]] = Field(default_factory=list, sa_type=JSON)
    occurred_at: datetime = Field(sa_type=DateTime(timezone=True))
    by: UUID
    note: str | None = Field(default=None, max_length=500)
    version: int = 1
