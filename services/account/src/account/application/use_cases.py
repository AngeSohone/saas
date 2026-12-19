"""Account use cases. Each receives the acting user and a unit-of-work factory."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from uuid import UUID

from gnango_kernel.clock import Clock, SystemClock
from gnango_kernel.errors import AlreadyExists, NotFound, PermissionDenied, VersionConflict
from gnango_kernel.money import Currency
from gnango_kernel.permissions import ROLE_PERMISSIONS, Actor, Permission, Role

from account.application.ports import UowFactory
from account.application.slugs import unique_slug
from account.domain.model import Invitation, InvitationStatus, Shop
from account.domain.slug import check_slug
from account.domain.subscriptions import Subscription


def _check_version(shop: Shop, expected: int | None) -> None:
    if expected is not None and shop.version != expected:
        raise VersionConflict(f"shop was modified (current version {shop.version})")


@dataclass(frozen=True)
class CreateShop:
    """Self-service creation (off by default: platform admins create shops and invite their owner)."""

    uow: UowFactory
    clock: Clock = field(default_factory=SystemClock)

    def __call__(
        self, *, user_id: UUID, email: str, name: str, country: str, currency: Currency | None = None
    ) -> Shop:
        shop = Shop.create(
            name=name,
            country=country,
            owner_id=user_id,
            owner_email=email,
            currency=currency,
            slug=unique_slug(self.uow, name),
        )
        with self.uow(shop.id) as uow:
            uow.shops.add(shop)
            uow.subscriptions.add(Subscription.start_trial(shop.id, shop.market, self.clock.now()))
            uow.commit()
        return shop


@dataclass(frozen=True)
class ListMyShops:
    uow: UowFactory

    def __call__(self, user_id: UUID) -> list[tuple[Shop, Role]]:
        with self.uow(system=True) as uow:
            shops = uow.shops.for_user(user_id)
        return [(s, role) for s in shops if (role := s.role_of(user_id)) is not None]


@dataclass(frozen=True)
class GetShop:
    uow: UowFactory

    def __call__(self, actor: Actor) -> Shop:
        actor.require(Permission.SHOP_SETTINGS_READ)
        with self.uow(actor.shop_id) as uow:
            shop = uow.shops.get(actor.shop_id)
        if shop is None:
            raise NotFound("shop not found")
        return shop


@dataclass(frozen=True)
class UpdateShop:
    uow: UowFactory

    def __call__(
        self,
        actor: Actor,
        *,
        expected_version: int,
        name: str | None = None,
        slug: str | None = None,
        currency: Currency | None = None,
        tax_rate: Decimal | None = None,
        languages: list[str] | None = None,
        return_window_days: int | None = None,
        delivery_fee: int | None = None,
        free_delivery_from: int | None = None,
        clear_free_delivery: bool = False,
        express_fee: int | None = None,
        clear_express: bool = False,
        logo: str | None = None,
        clear_logo: bool = False,
    ) -> Shop:
        actor.require(Permission.SHOP_SETTINGS_WRITE)
        if slug is not None:
            slug = check_slug(slug)
            with self.uow(system=True) as everyone:
                if everyone.shops.slug_taken(slug, excluding=actor.shop_id):
                    raise AlreadyExists("this address is already taken", code="SLUG_TAKEN")
        with self.uow(actor.shop_id) as uow:
            shop = uow.shops.get(actor.shop_id)
            if shop is None:
                raise NotFound("shop not found")
            _check_version(shop, expected_version)
            shop.update_profile(
                name=name,
                slug=slug,
                currency=currency,
                tax_rate=tax_rate,
                languages=languages,
                return_window_days=return_window_days,
                delivery_fee=delivery_fee,
                free_delivery_from=free_delivery_from,
                clear_free_delivery=clear_free_delivery,
                express_fee=express_fee,
                clear_express=clear_express,
                logo=logo,
                clear_logo=clear_logo,
            )
            uow.shops.save(shop)
            uow.commit()
        return shop


@dataclass(frozen=True)
class ChangeMember:
    uow: UowFactory

    def __call__(
        self, actor: Actor, user_id: UUID, *, role: Role | None = None, active: bool | None = None
    ) -> Shop:
        actor.require(Permission.MEMBERS_MANAGE)
        with self.uow(actor.shop_id) as uow:
            shop = uow.shops.get(actor.shop_id)
            if shop is None:
                raise NotFound("shop not found")
            shop.change_member(user_id, role=role, active=active)
            uow.shops.save(shop)
            uow.commit()
        return shop


@dataclass(frozen=True)
class InviteMember:
    uow: UowFactory
    clock: Clock
    ttl_days: int = 7

    def __call__(self, actor: Actor, *, email: str, role: Role) -> Invitation:
        actor.require(Permission.MEMBERS_MANAGE)
        with self.uow(actor.shop_id) as uow:
            shop = uow.shops.get(actor.shop_id)
            if shop is None:
                raise NotFound("shop not found")
            subscription = uow.subscriptions.get(shop.id)
            if subscription is not None:
                pending = len(uow.invitations.pending_for_shop(shop.id))
                subscription.check_users(sum(m.active for m in shop.members) + pending)
            invitation = Invitation.create(
                shop=shop,
                email=email,
                role=role,
                invited_by=actor.user_id,
                now=self.clock.now(),
                ttl_days=self.ttl_days,
            )
            uow.invitations.add(invitation)
            uow.commit()
        return invitation


@dataclass(frozen=True)
class ListInvitations:
    uow: UowFactory

    def __call__(self, actor: Actor) -> list[Invitation]:
        actor.require(Permission.MEMBERS_MANAGE)
        with self.uow(actor.shop_id) as uow:
            return uow.invitations.pending_for_shop(actor.shop_id)


@dataclass(frozen=True)
class RevokeInvitation:
    uow: UowFactory

    def __call__(self, actor: Actor, invitation_id: UUID) -> None:
        actor.require(Permission.MEMBERS_MANAGE)
        with self.uow(actor.shop_id) as uow:
            invitation = uow.invitations.get(invitation_id)
            if invitation is None or invitation.shop_id != actor.shop_id:
                raise NotFound("invitation not found")
            invitation.revoke()
            uow.invitations.save(invitation)
            uow.commit()


@dataclass(frozen=True)
class AcceptInvitation:
    uow: UowFactory
    clock: Clock

    def __call__(self, *, token: str, user_id: UUID, email: str, email_verified: bool) -> tuple[Shop, Role]:
        with self.uow(system=True) as lookup:
            invitation = lookup.invitations.by_token(token)
        if invitation is None or invitation.status is not InvitationStatus.PENDING:
            raise NotFound("invitation not found or no longer valid")
        with self.uow(invitation.shop_id) as uow:
            invitation = uow.invitations.get(invitation.id)
            shop = uow.shops.get(invitation.shop_id) if invitation else None
            if invitation is None or shop is None:
                raise NotFound("invitation not found")
            invitation.accept(
                user_id=user_id, email=email, email_verified=email_verified, now=self.clock.now()
            )
            shop.add_member(user_id, email, invitation.role)
            uow.invitations.save(invitation)
            uow.shops.save(shop)
            uow.commit()
        return shop, invitation.role


@dataclass(frozen=True)
class AuthzDecision:
    user_id: UUID
    shop_id: UUID
    role: Role
    permissions: frozenset[Permission]
    plan: str = "starter"
    status: str = "trial"
    features: frozenset[str] = frozenset()
    blocked: bool = False  # expired or suspended: only billing is reachable


class ShopSuspended(PermissionDenied):
    code = "SHOP_SUSPENDED"


#: what members still reach in a blocked shop: their plan, and paying for it (path prefixes)
OPEN_WHEN_BLOCKED = ("/api/v1/shop/subscription", "/api/v1/shop/billing", "/api/v1/me", "/api/v1/authz")


def reachable_when_blocked(method: str, uri: str) -> bool:
    path = uri.split("?", 1)[0].rstrip("/")
    if method.upper() == "GET" and path == "/api/v1/shop":
        return True
    return any(path == p or path.startswith(p + "/") for p in OPEN_WHEN_BLOCKED)


@dataclass(frozen=True)
class Authorize:
    """Called by the gateway for every request: may this user act in this shop, and as what, with which
    features of the shop's plan?"""

    uow: UowFactory
    clock: Clock = field(default_factory=SystemClock)

    def __call__(self, *, user_id: UUID, shop_id: UUID) -> AuthzDecision:
        with self.uow(shop_id) as uow:
            shop = uow.shops.get(shop_id)
            subscription = uow.subscriptions.get(shop_id)
        role = shop.role_of(user_id) if shop else None
        if role is None:
            raise PermissionDenied("you are not an active member of this shop")
        if subscription is None:
            return AuthzDecision(user_id, shop_id, role, ROLE_PERMISSIONS[role])
        now = self.clock.now()
        return AuthzDecision(
            user_id,
            shop_id,
            role,
            ROLE_PERMISSIONS[role],
            plan=subscription.plan.value,
            status=subscription.status(now).value,
            features=frozenset(f.value for f in subscription.features(now)),
            blocked=subscription.blocked(now),
        )


@dataclass(frozen=True)
class GetMySubscription:
    uow: UowFactory

    def __call__(self, actor: Actor) -> Subscription:
        actor.require(Permission.SHOP_SETTINGS_READ)
        with self.uow(actor.shop_id) as uow:
            subscription = uow.subscriptions.get(actor.shop_id)
        if subscription is None:
            raise NotFound("this shop has no subscription")
        return subscription


@dataclass(frozen=True)
class SubmitPayoutAccount:
    """The owner enters the account the shop is paid on (SPI merchant id or Stripe acct_, by market).
    It stays pending, payouts off, until a platform admin checks and enables it."""

    uow: UowFactory
    clock: Clock = field(default_factory=SystemClock)

    def __call__(self, actor: Actor, *, account_id: str, expected_version: int) -> Subscription:
        actor.require(Permission.PAYOUTS_MANAGE)
        with self.uow(actor.shop_id) as uow:
            subscription = uow.subscriptions.get(actor.shop_id)
            if subscription is None:
                raise NotFound("this shop has no subscription")
            if subscription.version != expected_version:
                raise VersionConflict(f"subscription was modified (current version {subscription.version})")
            subscription.submit_payout_account(now=self.clock.now(), by=actor.user_id, account_id=account_id)
            uow.subscriptions.save(subscription)
            uow.commit()
        return subscription
