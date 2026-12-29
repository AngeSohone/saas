from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from gnango_kernel.events import DomainEvent
from gnango_kernel.markets import Market
from gnango_kernel.money import Currency
from gnango_kernel.permissions import Role


@dataclass(frozen=True, kw_only=True)
class ShopCreated(DomainEvent):
    TYPE = "account.shop.created.v1"
    name: str
    country: str
    market: Market
    currency: Currency
    tax_rate: Decimal
    owner_user_id: UUID | None = None  # None: created by an admin, owner invited
    slug: str = ""  # additive field (still v1): the shop's subdomain
    product_types: list[str] = field(default_factory=list)  # additive (still v1): what the shop sells
    languages: list[str] = field(default_factory=list)  # additive (still v1)


@dataclass(frozen=True, kw_only=True)
class ShopUpdated(DomainEvent):
    TYPE = "account.shop.updated.v1"
    name: str
    currency: Currency
    tax_rate: Decimal
    languages: list[str]
    return_window_days: int
    delivery_fee: int = 0  # additive fields (still v1), minor units of the shop currency
    free_delivery_from: int | None = None
    express_fee: int | None = None  # None: express delivery not offered
    country: str | None = None  # additive fields (still v1): consumers that start late learn them here
    market: Market | None = None
    slug: str = ""  # additive field (still v1): the shop's subdomain
    product_types: list[str] = field(default_factory=list)  # additive (still v1)
    logo: str | None = None  # additive (still v1): the shop's logo
    manual_payments: dict[str, Any] = field(default_factory=dict)  # additive (still v1): PayPal, bank account


@dataclass(frozen=True, kw_only=True)
class MemberAdded(DomainEvent):
    TYPE = "account.member.added.v1"
    user_id: UUID
    email: str
    role: Role


@dataclass(frozen=True, kw_only=True)
class MemberUpdated(DomainEvent):
    TYPE = "account.member.updated.v1"
    user_id: UUID
    role: Role
    active: bool


@dataclass(frozen=True, kw_only=True)
class MemberInvited(DomainEvent):
    TYPE = "account.member.invited.v1"
    invitation_id: UUID
    email: str
    role: Role
    accept_token: str
    expires_at: datetime
    shop_name: str


@dataclass(frozen=True, kw_only=True)
class PlatformIntegrationConfigured(DomainEvent):
    """Audit trail of platform integration changes. Names the fields changed, never their values."""

    TYPE = "account.platform_integration.configured.v1"
    provider: str
    environment: str
    enabled: bool
    changed_fields: list[str]
    by: UUID


@dataclass(frozen=True, kw_only=True)
class ShopSuspended(DomainEvent):
    """A platform admin suspended the shop (an expired plan blocks it without an event: see status)."""

    TYPE = "account.shop.suspended.v1"
    reason: str  # non_payment | other
    note: str | None
    by: UUID


@dataclass(frozen=True, kw_only=True)
class ShopReinstated(DomainEvent):
    TYPE = "account.shop.reinstated.v1"
    by: UUID | None  # None: lifted by a payment


@dataclass(frozen=True, kw_only=True)
class SubscriptionPaid(DomainEvent):
    """A subscription payment was received (recorded by an admin, or confirmed by the payment provider)."""

    TYPE = "account.subscription.paid.v1"
    payment_id: UUID
    plan: str
    months: int
    amount_minor: int
    currency: str
    method: str


@dataclass(frozen=True, kw_only=True)
class PayoutAccountSubmitted(DomainEvent):
    """An owner entered the account the shop is paid on; payouts wait for a platform admin to check it."""

    TYPE = "account.payout_account.submitted.v1"
    provider: str  # spi | stripe
    account_hint: str  # masked: never the full identifier in events
    by: UUID


@dataclass(frozen=True, kw_only=True)
class SubscriptionChanged(DomainEvent):
    """Plan, period or features of a shop changed (catalog enforces max_products and max_storage_mb, marketing
    the features)."""

    TYPE = "account.subscription.changed.v1"
    plan: str
    status: str
    ends_at: datetime | None
    features: list[str]
    max_users: int | None
    max_products: int | None
    max_storage_mb: int | None = None  # photos and videos, enforced by catalog
    #: where the shop is paid, once an admin has enabled it (identifiers, never secrets): sales needs the
    #: Stripe connected account to create checkouts on it
    stripe_account_id: str | None = None
    spi_merchant_id: str | None = None
