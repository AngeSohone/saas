from __future__ import annotations

from decimal import Decimal
from typing import Any
from uuid import UUID

from gnango_db.base import Timestamped
from gnango_messaging.tables import InboxMessage, OutboxMessage  # noqa: F401
from sqlalchemy import JSON, BigInteger, Numeric, UniqueConstraint
from sqlalchemy.orm import registry
from sqlmodel import Field, SQLModel


class Table(SQLModel, registry=registry()):
    """Own registry and metadata: services share no schema (and tests import several)."""


class ShopSettingsRow(Timestamped, Table, table=True):
    __tablename__ = "shop_settings"

    shop_id: UUID = Field(primary_key=True)
    currency: str = Field(max_length=3)
    tax_rate: Decimal = Field(sa_type=Numeric(5, 2))


class ShopLimitsRow(Timestamped, Table, table=True):
    """The shop's plan limits (account.subscription.changed.v1); None: unlimited."""

    __tablename__ = "shop_limits"

    shop_id: UUID = Field(primary_key=True)
    max_products: int | None = None
    max_storage_mb: int | None = None
    version: int = 0


class CategoryRow(Timestamped, Table, table=True):
    __tablename__ = "categories"

    id: UUID = Field(primary_key=True)
    shop_id: UUID = Field(index=True)
    name: str = Field(max_length=80)
    parent_id: UUID | None = None
    product_type: str | None = Field(default=None, max_length=20)
    version: int = 1


class ProviderRow(Timestamped, Table, table=True):
    __tablename__ = "providers"

    id: UUID = Field(primary_key=True)
    shop_id: UUID = Field(index=True)
    name: str = Field(max_length=120)
    contact_name: str | None = Field(default=None, max_length=120)
    phone: str | None = Field(default=None, max_length=32)
    email: str | None = Field(default=None, max_length=254)
    address: str | None = Field(default=None, max_length=300)
    payment_terms: str | None = Field(default=None, max_length=120)
    lead_time_days: int = 7
    notes: str | None = None
    active: bool = True
    version: int = 1


class ProductRow(Timestamped, Table, table=True):
    __tablename__ = "products"

    id: UUID = Field(primary_key=True)
    shop_id: UUID = Field(index=True)
    name: str = Field(max_length=160)
    category_id: UUID | None = Field(default=None, index=True)
    brand: str | None = Field(default=None, max_length=80)
    description: str | None = None
    unit: str = Field(max_length=10)
    tax_rate: Decimal | None = Field(default=None, sa_type=Numeric(5, 2))
    discount: dict[str, Any] | None = Field(default=None, sa_type=JSON)
    images: list[str] = Field(default_factory=list, sa_type=JSON)
    video: str | None = Field(default=None, max_length=512)
    active: bool = True
    published: bool = Field(default=True, sa_column_kwargs={"server_default": "true"})
    provider_id: UUID | None = Field(default=None, foreign_key="providers.id", index=True)
    version: int = 1


class VariantRow(Timestamped, Table, table=True):
    __tablename__ = "variants"
    __table_args__ = (UniqueConstraint("shop_id", "sku", name="uq_variants_shop_sku"),)

    id: UUID = Field(primary_key=True)
    shop_id: UUID = Field(index=True)
    product_id: UUID = Field(foreign_key="products.id", index=True)
    position: int = 0
    sku: str = Field(max_length=64)
    barcode: str | None = Field(default=None, max_length=128, index=True)
    qr_code: str | None = Field(default=None, max_length=512)
    attributes: dict[str, Any] = Field(default_factory=dict, sa_type=JSON)
    title: str | None = Field(default=None, max_length=80)
    prices: list[dict[str, Any]] = Field(default_factory=list, sa_type=JSON)
    min_stock: int = 0
    active: bool = True
    cost_amount: int | None = Field(default=None, sa_type=BigInteger)
    cost_currency: str | None = Field(default=None, max_length=3)
