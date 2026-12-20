from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol, Self
from uuid import UUID

from account.domain.billing import PaymentMethod, SubscriptionPayment
from account.domain.integrations import PlatformIntegration, Provider
from account.domain.model import Invitation, Shop
from account.domain.subscriptions import Subscription


class ShopRepository(Protocol):
    def get(self, shop_id: UUID) -> Shop | None: ...
    def add(self, shop: Shop) -> None: ...
    def save(self, shop: Shop) -> None:
        """Persist changes; raises VersionConflict if the stored version changed meanwhile."""
        ...

    def for_user(self, user_id: UUID) -> list[Shop]: ...
    def slug_taken(self, slug: str, *, excluding: UUID | None = None) -> bool:
        """Is this subdomain used by another shop? Needs a system unit of work (shops are tenant-scoped)."""
        ...

    def all(self) -> list[Shop]:
        """Every shop (platform admin, system session)."""
        ...


class InvitationRepository(Protocol):
    def get(self, invitation_id: UUID) -> Invitation | None: ...
    def by_token(self, token: str) -> Invitation | None: ...
    def add(self, invitation: Invitation) -> None: ...
    def save(self, invitation: Invitation) -> None: ...
    def pending_for_shop(self, shop_id: UUID) -> list[Invitation]: ...


class SubscriptionRepository(Protocol):
    def get(self, shop_id: UUID) -> Subscription | None: ...
    def all(self) -> list[Subscription]: ...
    def add(self, subscription: Subscription) -> None: ...
    def save(self, subscription: Subscription) -> None: ...


class PaymentRepository(Protocol):
    def get(self, payment_id: UUID) -> SubscriptionPayment | None: ...
    def for_shop(self, shop_id: UUID) -> list[SubscriptionPayment]: ...
    def paid_between(self, start: datetime, end: datetime) -> list[SubscriptionPayment]:
        """Every shop's paid payments with `start <= paid_at < end` (needs a system unit of work)."""
        ...

    def add(self, payment: SubscriptionPayment) -> None: ...
    def save(self, payment: SubscriptionPayment) -> None: ...


@dataclass(frozen=True)
class Checkout:
    provider_ref: str
    checkout_url: str


class PaymentGateway(Protocol):
    """Starts an online subscription payment at SPI or Stripe; confirmation arrives later (webhook)."""

    def available(self, method: PaymentMethod) -> bool: ...
    def start(self, payment: SubscriptionPayment, *, shop_name: str) -> Checkout: ...


class IntegrationRepository(Protocol):
    """Platform-level rows (no shop, no RLS)."""

    def get(self, provider: Provider) -> PlatformIntegration | None: ...
    def all(self) -> list[PlatformIntegration]: ...
    def add(self, integration: PlatformIntegration) -> None: ...
    def save(self, integration: PlatformIntegration) -> None:
        """Persist changes; raises VersionConflict if the stored version changed meanwhile."""
        ...


class PlanSettingsRepository(Protocol):
    """What an admin changed about the plans (platform-level rows, no RLS): {plan: settings}."""

    def all(self) -> dict[str, dict[str, Any]]: ...
    def put(self, plan: str, data: dict[str, Any], updated_by: UUID) -> None: ...


class SecretBox(Protocol):
    """Encrypts integration secrets at rest (Fernet keys from settings; Vault Transit in production)."""

    def seal(self, plaintext: str) -> bytes: ...
    def open(self, ciphertext: bytes) -> str: ...


class AccountUnitOfWork(Protocol):
    shops: ShopRepository
    invitations: InvitationRepository
    integrations: IntegrationRepository
    subscriptions: SubscriptionRepository
    payments: PaymentRepository
    plan_settings: PlanSettingsRepository

    def __enter__(self) -> Self: ...
    def __exit__(self, *exc: object) -> None: ...
    def commit(self) -> None: ...


class UowFactory(Protocol):
    def __call__(self, shop_id: UUID | None = None, *, system: bool = False) -> AccountUnitOfWork: ...


class InvitationMailer(Protocol):
    """Emails an invitation link. Best effort: it never blocks nor fails the invitation."""

    enabled: bool

    def send_invitation(
        self,
        *,
        to: str,
        shop_name: str,
        role: str,
        link: str,
        language: str,
        expires_in_days: int,
        temporary_password: str | None = None,
    ) -> None: ...


class StripeConnectPort(Protocol):
    def create_account(self, *, shop_id: str, country: str, email: str | None, name: str) -> str: ...
    def onboarding_link(self, account_id: str, *, return_url: str, refresh_url: str) -> str: ...
    def is_ready(self, account_id: str) -> bool: ...


class PayoutMailer(Protocol):
    enabled: bool

    def send_payout_confirmation(
        self, *, to: str, shop_name: str, provider: str, hint: str, link: str, language: str
    ) -> None: ...


class IdentityProvisioner(Protocol):
    """Creates the sign-in account of an invited person in the identity provider."""

    enabled: bool

    def provision(self, email: str) -> str | None:
        """Create the account with a temporary password (to change at first sign-in) and return that
        password; None when an account for this e-mail already exists. Raises on provider failure."""
        ...
