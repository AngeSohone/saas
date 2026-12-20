from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from gnango_db.base import Timestamped
from gnango_messaging.tables import InboxMessage, OutboxMessage  # noqa: F401  (same metadata)
from sqlalchemy import JSON, BigInteger, DateTime, Numeric
from sqlalchemy.orm import registry
from sqlmodel import Field, SQLModel


class Table(SQLModel, registry=registry()):
    """Own registry and metadata: services share no schema (and tests import several)."""


class ShopRow(Timestamped, Table, table=True):
    __tablename__ = "shops"

    id: UUID = Field(primary_key=True)
    name: str = Field(max_length=120)
    slug: str | None = Field(default=None, max_length=40, unique=True)
    country: str = Field(max_length=2)
    currency: str = Field(max_length=3)
    tax_rate: Decimal = Field(sa_type=Numeric(5, 2))
    languages: list[str] = Field(sa_type=JSON)
    return_window_days: int = 7
    delivery_fee: int = 0
    free_delivery_from: int | None = None
    express_fee: int | None = None
    logo: str | None = Field(default=None, max_length=512)
    manual_payments: dict[str, Any] = Field(default_factory=dict, sa_type=JSON)
    siret: str | None = Field(default=None, max_length=14)
    product_types: list[str] = Field(default_factory=list, sa_type=JSON)
    version: int = 1


class MemberRow(Timestamped, Table, table=True):
    __tablename__ = "members"

    shop_id: UUID = Field(primary_key=True, foreign_key="shops.id")
    user_id: UUID = Field(primary_key=True, index=True)
    email: str = Field(max_length=254)
    role: str = Field(max_length=20)
    active: bool = True


class InvitationRow(Timestamped, Table, table=True):
    __tablename__ = "invitations"

    id: UUID = Field(primary_key=True)
    shop_id: UUID = Field(foreign_key="shops.id", index=True)
    email: str = Field(max_length=254)
    role: str = Field(max_length=20)
    token: str = Field(max_length=100, unique=True)
    expires_at: datetime = Field(sa_type=DateTime(timezone=True))
    invited_by: UUID
    status: str = Field(max_length=20)
    accepted_by: UUID | None = None
    version: int = 1


class PlatformIntegrationRow(Timestamped, Table, table=True):
    """Platform-level (no shop_id, no RLS).

    secrets: {name: {"ciphertext": <Fernet token>, "hint": "sk_test_…4242"}}
    """

    __tablename__ = "platform_integrations"

    provider: str = Field(primary_key=True, max_length=40)
    environment: str = Field(max_length=20)
    enabled: bool = False
    settings: dict[str, str] = Field(sa_type=JSON)
    secrets: dict[str, dict[str, str]] = Field(sa_type=JSON)
    updated_by: UUID | None = None
    version: int = 1


class PlanSettingsRow(Timestamped, Table, table=True):
    """What a platform admin changed about a plan (platform-level, no RLS).

    data: {"features": [...], "max_users": int|None, "max_products": int|None, "prices": {currency: minor}}
    """

    __tablename__ = "plan_settings"

    plan: str = Field(primary_key=True, max_length=20)
    data: dict[str, Any] = Field(sa_type=JSON)
    updated_by: UUID | None = None


class SubscriptionRow(Timestamped, Table, table=True):
    """One per shop (tenant table, RLS). overrides: {feature: bool}."""

    __tablename__ = "subscriptions"

    shop_id: UUID = Field(primary_key=True, foreign_key="shops.id")
    plan: str = Field(max_length=20)
    trial_ends_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))
    period_start: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))
    period_end: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))
    overrides: dict[str, bool] = Field(sa_type=JSON)
    spi_enabled: bool = False
    spi_merchant_id: str | None = Field(default=None, max_length=120)
    stripe_enabled: bool = False
    stripe_account_id: str | None = Field(default=None, max_length=80)
    spi_pending: bool = False
    stripe_pending: bool = False
    payout_submitted_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))
    payout_submitted_by: UUID | None = None
    payout_confirm_hash: str | None = Field(default=None, max_length=64)
    payout_confirm_expires_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))
    suspension_reason: str | None = Field(default=None, max_length=20)
    suspension_note: str | None = Field(default=None, max_length=500)
    suspended_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))
    suspended_by: UUID | None = None
    version: int = 1


class SubscriptionPaymentRow(Timestamped, Table, table=True):
    """Payments of a shop's plan (tenant table, RLS)."""

    __tablename__ = "subscription_payments"

    id: UUID = Field(primary_key=True)
    shop_id: UUID = Field(foreign_key="shops.id", index=True)
    plan: str = Field(max_length=20)
    months: int
    amount_minor: int = Field(sa_type=BigInteger)
    currency: str = Field(max_length=3)
    method: str = Field(max_length=20)
    status: str = Field(max_length=10)
    reference: str | None = Field(default=None, max_length=120)
    provider_ref: str | None = Field(default=None, max_length=120, index=True)
    checkout_url: str | None = Field(default=None, max_length=500)
    created_at: datetime = Field(sa_type=DateTime(timezone=True))
    created_by: UUID
    paid_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))
    version: int = 1
