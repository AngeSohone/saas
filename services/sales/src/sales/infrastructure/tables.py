from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from gnango_db.base import Timestamped
from gnango_messaging.tables import InboxMessage, OutboxMessage  # noqa: F401
from sqlalchemy import JSON, DateTime, Index, Numeric, UniqueConstraint, text
from sqlalchemy.orm import registry
from sqlmodel import Field, SQLModel


class Table(SQLModel, registry=registry()):
    """Own registry and metadata: services share no schema (and tests import several)."""


def _at(nullable: bool = False) -> Any:
    return Field(default=None, sa_type=DateTime(timezone=True), nullable=nullable)


class ShopProfileRow(Timestamped, Table, table=True):
    __tablename__ = "shop_profiles"

    shop_id: UUID = Field(primary_key=True)
    name: str = Field(default="", max_length=120)
    currency: str | None = Field(default=None, max_length=3)
    country: str | None = Field(default=None, max_length=2)
    market: str | None = Field(default=None, max_length=20)
    features: list[str] = Field(default_factory=list, sa_type=JSON)
    blocked: bool = False
    plan_ends_at: datetime | None = _at(nullable=True)
    subscription_version: int = 0
    stripe_account_id: str | None = Field(default=None, max_length=64)
    spi_merchant_id: str | None = Field(default=None, max_length=120)
    delivery_fee: int = 0
    free_delivery_from: int | None = None
    express_fee: int | None = None
    tax_rate: Decimal = Field(default=Decimal(0), sa_type=Numeric(5, 2))
    slug: str | None = Field(default=None, max_length=40, index=True)
    logo: str | None = Field(default=None, max_length=512)
    manual_payments: dict[str, Any] = Field(default_factory=dict, sa_type=JSON)


class ProductRefRow(Timestamped, Table, table=True):
    __tablename__ = "product_refs"

    product_id: UUID = Field(primary_key=True)
    shop_id: UUID = Field(index=True)
    name: str = Field(max_length=200)
    description: str | None = None
    brand: str | None = Field(default=None, max_length=120)
    images: list[str] = Field(default_factory=list, sa_type=JSON)
    video: str | None = Field(default=None, max_length=512)
    active: bool = True
    published: bool = Field(default=True, sa_column_kwargs={"server_default": "true"})
    variants: dict[str, Any] = Field(default_factory=dict, sa_type=JSON)
    version: int = 0
    tax_rate: Decimal | None = Field(default=None, sa_type=Numeric(5, 2))
    category_id: UUID | None = Field(default=None, index=True)


class CategoryRefRow(Timestamped, Table, table=True):
    __tablename__ = "category_refs"

    category_id: UUID = Field(primary_key=True)
    shop_id: UUID = Field(index=True)
    name: str = Field(max_length=80)
    parent_id: UUID | None = None
    version: int = 0


class VariantRefRow(Timestamped, Table, table=True):
    __tablename__ = "variant_refs"

    variant_id: UUID = Field(primary_key=True)
    shop_id: UUID = Field(index=True)
    product_id: UUID = Field(index=True)


class AvailabilityRow(Timestamped, Table, table=True):
    __tablename__ = "availability"

    variant_id: UUID = Field(primary_key=True)
    location_id: UUID = Field(primary_key=True)
    shop_id: UUID = Field(index=True)
    available: int = 0
    version: int = 0  # stock item version of the last event applied


class CustomerRow(Timestamped, Table, table=True):
    __tablename__ = "customers"
    __table_args__ = (
        UniqueConstraint("shop_id", "phone"),
        # one customer per email in a shop (emails are stored lower-case)
        Index(
            "uq_customers_shop_email",
            "shop_id",
            "email",
            unique=True,
            postgresql_where=text("email IS NOT NULL"),
        ),
    )

    id: UUID = Field(primary_key=True)
    shop_id: UUID = Field(index=True)
    phone: str = Field(max_length=20)
    name: str = Field(max_length=120)
    email: str | None = Field(default=None, max_length=200)
    country: str | None = Field(default=None, max_length=2)
    city: str | None = Field(default=None, max_length=120)
    socials: dict[str, str] = Field(default_factory=dict, sa_type=JSON)
    notes: str | None = None
    whatsapp_consent: str = Field(default="unknown", max_length=12)
    whatsapp_consent_at: datetime | None = _at(nullable=True)
    whatsapp_consent_source: str | None = Field(default=None, max_length=12)
    created_at: datetime = Field(sa_type=DateTime(timezone=True))
    orders_count: int = 0
    total_spent_amount: int | None = None
    total_spent_currency: str | None = Field(default=None, max_length=3)
    first_purchase_at: datetime | None = _at(nullable=True)
    last_purchase_at: datetime | None = _at(nullable=True)
    version: int = 1


class OrderRow(Timestamped, Table, table=True):
    __tablename__ = "orders"
    __table_args__ = (UniqueConstraint("shop_id", "number"),)

    id: UUID = Field(primary_key=True)
    shop_id: UUID = Field(index=True)
    number: str = Field(max_length=20)
    token: str = Field(max_length=64, unique=True)
    channel: str = Field(max_length=20)
    status: str = Field(max_length=20, index=True)
    customer_id: UUID = Field(index=True)
    buyer: dict[str, Any] = Field(default_factory=dict, sa_type=JSON)
    lines: list[dict[str, Any]] = Field(default_factory=list, sa_type=JSON)
    currency: str = Field(max_length=3)
    total_amount: int = 0
    created_at: datetime = Field(sa_type=DateTime(timezone=True))
    expires_at: datetime | None = _at(nullable=True)
    campaign_id: UUID | None = None
    created_by: UUID | None = None
    note: str | None = Field(default=None, max_length=500)
    paid_at: datetime | None = _at(nullable=True)
    closed_reason: str | None = Field(default=None, max_length=200)
    shortages: list[dict[str, Any]] = Field(default_factory=list, sa_type=JSON)
    delivery: dict[str, Any] | None = Field(default=None, sa_type=JSON)
    delivery_fee_amount: int = 0
    delivery_option: str = Field(default="standard", max_length=10)
    delivery_tax_rate: Decimal = Field(default=Decimal(0), sa_type=Numeric(5, 2))
    pay_on_delivery: bool = False
    courier_token: str | None = Field(default=None, max_length=64, unique=True)
    courier_phone: str | None = Field(default=None, max_length=20)
    courier_fee: int | None = None
    courier_settled_at: datetime | None = _at(nullable=True)
    language: str = Field(default="fr", max_length=5)
    carrier: str | None = Field(default=None, max_length=60)
    tracking_code: str | None = Field(default=None, max_length=80)
    tracking_url: str | None = Field(default=None, max_length=300)
    shipped_at: datetime | None = _at(nullable=True)
    delivered_at: datetime | None = _at(nullable=True)
    review_invited_at: datetime | None = _at(nullable=True)
    hold_ended_at: datetime | None = _at(nullable=True)
    version: int = 1


class ReviewRow(Timestamped, Table, table=True):
    __tablename__ = "reviews"
    __table_args__ = (UniqueConstraint("order_id", "product_id"),)

    id: UUID = Field(primary_key=True)
    shop_id: UUID = Field(index=True)
    product_id: UUID = Field(index=True)
    order_id: UUID = Field(index=True)
    author: str = Field(max_length=60)
    rating: int
    comment: str | None = Field(default=None, max_length=1000)
    hidden: bool = False
    created_at: datetime = Field(sa_type=DateTime(timezone=True))


class ExpenseRow(Timestamped, Table, table=True):
    __tablename__ = "expenses"

    id: UUID = Field(primary_key=True)
    shop_id: UUID = Field(index=True)
    spent_on: date = Field(index=True)
    category: str = Field(max_length=20)
    label: str = Field(max_length=120)
    amount: int
    currency: str = Field(max_length=3)
    created_by: UUID | None = None


class PaymentRow(Timestamped, Table, table=True):
    __tablename__ = "payments"

    id: UUID = Field(primary_key=True)
    shop_id: UUID = Field(index=True)
    order_id: UUID = Field(index=True)
    method: str = Field(max_length=20)
    status: str = Field(max_length=20, index=True)
    amount: int
    currency: str = Field(max_length=3)
    created_at: datetime = Field(sa_type=DateTime(timezone=True))
    provider_ref: str | None = Field(default=None, max_length=100)
    checkout_url: str | None = Field(default=None, max_length=500)
    qr_payload: str | None = Field(default=None, max_length=1000)
    confirmed_at: datetime | None = _at(nullable=True)
    failure_reason: str | None = Field(default=None, max_length=200)
    version: int = 1


class SaleRow(Timestamped, Table, table=True):
    __tablename__ = "sales"
    __table_args__ = (UniqueConstraint("shop_id", "receipt_number"),)

    id: UUID = Field(primary_key=True)
    shop_id: UUID = Field(index=True)
    order_id: UUID = Field(unique=True)
    order_number: str = Field(max_length=20)
    receipt_number: str = Field(max_length=20)
    token: str = Field(max_length=64, unique=True)
    channel: str = Field(max_length=20, index=True)
    customer_id: UUID = Field(index=True)
    buyer: dict[str, Any] = Field(default_factory=dict, sa_type=JSON)
    lines: list[dict[str, Any]] = Field(default_factory=list, sa_type=JSON)
    total_amount: int
    currency: str = Field(max_length=3)
    payment_method: str = Field(max_length=20)
    paid_at: datetime = Field(sa_type=DateTime(timezone=True))
    campaign_id: UUID | None = None
    sold_by: UUID | None = None
    delivery_fee_amount: int = 0
    delivery_option: str = Field(default="standard", max_length=10)
    delivery_tax_rate: Decimal = Field(default=Decimal(0), sa_type=Numeric(5, 2))
    version: int = 1


class CounterRow(Timestamped, Table, table=True):
    __tablename__ = "counters"

    shop_id: UUID = Field(primary_key=True)
    key: str = Field(primary_key=True, max_length=40)
    value: int = 0
