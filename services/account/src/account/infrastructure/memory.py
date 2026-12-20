"""In-memory adapters: used by unit/API tests and for running without a database."""

from __future__ import annotations

import copy
from datetime import datetime
from typing import Any
from uuid import UUID

from gnango_db.uow import InMemoryUnitOfWork, TrackingRepository
from gnango_kernel.errors import VersionConflict

from account.domain.billing import PaymentStatus, SubscriptionPayment
from account.domain.integrations import PlatformIntegration, Provider
from account.domain.model import Invitation, InvitationStatus, Shop
from account.domain.subscriptions import Subscription


class _Store:
    def __init__(self) -> None:
        self.shops: dict[UUID, Shop] = {}
        self.invitations: dict[UUID, Invitation] = {}
        self.integrations: dict[Provider, PlatformIntegration] = {}
        self.subscriptions: dict[UUID, Subscription] = {}
        self.payments: dict[UUID, SubscriptionPayment] = {}
        self.plan_settings: dict[str, dict[str, Any]] = {}


def _save(store: dict, aggregate) -> None:  # type: ignore[no-untyped-def]
    current = store.get(aggregate.id)
    if current is None or current.version != aggregate.version:
        raise VersionConflict("stale aggregate")
    aggregate.version += 1
    store[aggregate.id] = copy.deepcopy(aggregate)


class InMemoryShopRepository(TrackingRepository):
    def __init__(self, store: _Store) -> None:
        super().__init__()
        self._s = store

    def get(self, shop_id: UUID) -> Shop | None:
        shop = self._s.shops.get(shop_id)
        return self._track(copy.deepcopy(shop)) if shop else None

    def add(self, shop: Shop) -> None:
        self._s.shops[shop.id] = copy.deepcopy(shop)
        self._track(shop)

    def save(self, shop: Shop) -> None:
        _save(self._s.shops, shop)
        self._track(shop)

    def slug_taken(self, slug: str, *, excluding: UUID | None = None) -> bool:
        return any(s.slug == slug and s.id != excluding for s in self._s.shops.values())

    def all(self) -> list[Shop]:
        return [copy.deepcopy(s) for s in self._s.shops.values()]

    def for_user(self, user_id: UUID) -> list[Shop]:
        return [copy.deepcopy(s) for s in self._s.shops.values() if s.member(user_id)]


class InMemoryInvitationRepository(TrackingRepository):
    def __init__(self, store: _Store) -> None:
        super().__init__()
        self._s = store

    def get(self, invitation_id: UUID) -> Invitation | None:
        inv = self._s.invitations.get(invitation_id)
        return self._track(copy.deepcopy(inv)) if inv else None

    def by_token(self, token: str) -> Invitation | None:
        inv = next((i for i in self._s.invitations.values() if i.token == token), None)
        return self._track(copy.deepcopy(inv)) if inv else None

    def add(self, invitation: Invitation) -> None:
        self._s.invitations[invitation.id] = copy.deepcopy(invitation)
        self._track(invitation)

    def save(self, invitation: Invitation) -> None:
        _save(self._s.invitations, invitation)
        self._track(invitation)

    def pending_for_shop(self, shop_id: UUID) -> list[Invitation]:
        return [
            copy.deepcopy(i)
            for i in self._s.invitations.values()
            if i.shop_id == shop_id and i.status is InvitationStatus.PENDING
        ]


class InMemoryIntegrationRepository(TrackingRepository):
    def __init__(self, store: _Store) -> None:
        super().__init__()
        self._s = store

    def get(self, provider: Provider) -> PlatformIntegration | None:
        found = self._s.integrations.get(provider)
        return self._track(copy.deepcopy(found)) if found else None

    def all(self) -> list[PlatformIntegration]:
        return [copy.deepcopy(i) for i in self._s.integrations.values()]

    def add(self, integration: PlatformIntegration) -> None:
        integration.version = 1
        self._s.integrations[integration.provider] = copy.deepcopy(integration)
        self._track(integration)

    def save(self, integration: PlatformIntegration) -> None:
        current = self._s.integrations.get(integration.provider)
        if current is None or current.version != integration.version:
            raise VersionConflict("stale aggregate")
        integration.version += 1
        self._s.integrations[integration.provider] = copy.deepcopy(integration)
        self._track(integration)


class InMemorySubscriptionRepository(TrackingRepository):
    def __init__(self, store: _Store) -> None:
        super().__init__()
        self._s = store

    def get(self, shop_id: UUID) -> Subscription | None:
        found = self._s.subscriptions.get(shop_id)
        return self._track(copy.deepcopy(found)) if found else None

    def all(self) -> list[Subscription]:
        return [copy.deepcopy(s) for s in self._s.subscriptions.values()]

    def add(self, subscription: Subscription) -> None:
        subscription.version = 1
        self._s.subscriptions[subscription.shop_id] = copy.deepcopy(subscription)
        self._track(subscription)

    def save(self, subscription: Subscription) -> None:
        current = self._s.subscriptions.get(subscription.shop_id)
        if current is None or current.version != subscription.version:
            raise VersionConflict("stale aggregate")
        subscription.version += 1
        self._s.subscriptions[subscription.shop_id] = copy.deepcopy(subscription)
        self._track(subscription)


class InMemoryPaymentRepository(TrackingRepository):
    def __init__(self, store: _Store) -> None:
        super().__init__()
        self._s = store

    def get(self, payment_id: UUID) -> SubscriptionPayment | None:
        found = self._s.payments.get(payment_id)
        return self._track(copy.deepcopy(found)) if found else None

    def for_shop(self, shop_id: UUID) -> list[SubscriptionPayment]:
        mine = [copy.deepcopy(p) for p in self._s.payments.values() if p.shop_id == shop_id]
        return sorted(mine, key=lambda p: p.created_at, reverse=True)

    def paid_between(self, start: datetime, end: datetime) -> list[SubscriptionPayment]:
        found = [
            copy.deepcopy(p)
            for p in self._s.payments.values()
            if p.status is PaymentStatus.PAID and p.paid_at and start <= p.paid_at < end
        ]
        return sorted(found, key=lambda p: p.paid_at or start)

    def add(self, payment: SubscriptionPayment) -> None:
        payment.version = 1
        self._s.payments[payment.id] = copy.deepcopy(payment)
        self._track(payment)

    def save(self, payment: SubscriptionPayment) -> None:
        current = self._s.payments.get(payment.id)
        if current is None or current.version != payment.version:
            raise VersionConflict("stale aggregate")
        payment.version += 1
        self._s.payments[payment.id] = copy.deepcopy(payment)
        self._track(payment)


class InMemoryPlanSettingsRepository(TrackingRepository):
    def __init__(self, store: _Store) -> None:
        super().__init__()
        self._s = store

    def all(self) -> dict[str, dict[str, Any]]:
        return copy.deepcopy(self._s.plan_settings)

    def put(self, plan: str, data: dict[str, Any], updated_by: UUID) -> None:
        self._s.plan_settings[plan] = copy.deepcopy(data)


class InMemoryAccountUow(InMemoryUnitOfWork):
    def __init__(self) -> None:
        super().__init__()
        self.store = _Store()
        self.shops = InMemoryShopRepository(self.store)
        self.invitations = InMemoryInvitationRepository(self.store)
        self.integrations = InMemoryIntegrationRepository(self.store)
        self.subscriptions = InMemorySubscriptionRepository(self.store)
        self.payments = InMemoryPaymentRepository(self.store)
        self.plan_settings = InMemoryPlanSettingsRepository(self.store)

    def _repositories(self) -> list[TrackingRepository]:
        return [
            self.shops,
            self.invitations,
            self.integrations,
            self.subscriptions,
            self.payments,
            self.plan_settings,
        ]

    def __call__(self, shop_id: UUID | None = None, *, system: bool = False) -> InMemoryAccountUow:
        """Acts as its own factory (tenant scoping is enforced by the SQL adapter's RLS)."""
        return self
