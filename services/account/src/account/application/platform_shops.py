"""Shop administration by platform admins: shops and their owners, plans, demo and paid periods,
feature switches and the shop's payment accounts."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

from gnango_kernel.clock import Clock
from gnango_kernel.errors import NotFound, VersionConflict
from gnango_kernel.money import Currency
from gnango_kernel.permissions import Role

from account.application.integrations import Operator
from account.application.ports import UowFactory
from account.application.slugs import unique_slug
from account.domain.model import Invitation, Shop
from account.domain.subscriptions import TRIAL_DAYS, Feature, Plan, Subscription


@dataclass(frozen=True)
class ShopOverview:
    shop: Shop
    subscription: Subscription | None
    pending_invitations: list[Invitation]


@dataclass(frozen=True)
class ListShops:
    uow: UowFactory

    def __call__(self, operator: Operator, q: str | None = None) -> list[ShopOverview]:
        operator.require_admin()
        with self.uow(system=True) as uow:
            shops = uow.shops.all()
            subs = {s.shop_id: s for s in uow.subscriptions.all()}
            invitations = {s.id: uow.invitations.pending_for_shop(s.id) for s in shops}
        needle = (q or "").strip().lower()
        out = [ShopOverview(s, subs.get(s.id), invitations[s.id]) for s in shops]
        if needle:
            out = [
                o
                for o in out
                if needle in o.shop.name.lower()
                or any(needle in m.email for m in o.shop.members)
                or any(needle in i.email for i in o.pending_invitations)
            ]
        return out


@dataclass(frozen=True)
class GetShopOverview:
    uow: UowFactory

    def __call__(self, operator: Operator, shop_id: UUID) -> ShopOverview:
        operator.require_admin()
        with self.uow(shop_id) as uow:
            shop = uow.shops.get(shop_id)
            if shop is None:
                raise NotFound("shop not found")
            return ShopOverview(
                shop, uow.subscriptions.get(shop_id), uow.invitations.pending_for_shop(shop_id)
            )


@dataclass(frozen=True)
class RenameShop:
    """A platform admin renames a shop. Its address (slug) stays: links and QR codes keep working."""

    uow: UowFactory

    def __call__(self, operator: Operator, shop_id: UUID, *, name: str) -> ShopOverview:
        operator.require_admin()
        with self.uow(shop_id) as uow:
            shop = uow.shops.get(shop_id)
            if shop is None:
                raise NotFound("shop not found")
            shop.update_profile(name=name)
            uow.shops.save(shop)
            uow.commit()
            return ShopOverview(
                shop, uow.subscriptions.get(shop_id), uow.invitations.pending_for_shop(shop_id)
            )


@dataclass(frozen=True)
class SetShopProductTypes:
    """A platform admin changes what a shop sells (the catalogue gets a category for each new type)."""

    uow: UowFactory

    def __call__(self, operator: Operator, shop_id: UUID, *, product_types: list[str]) -> ShopOverview:
        operator.require_admin()
        with self.uow(shop_id) as uow:
            shop = uow.shops.get(shop_id)
            if shop is None:
                raise NotFound("shop not found")
            shop.set_product_types(product_types)
            uow.shops.save(shop)
            uow.commit()
            return ShopOverview(
                shop, uow.subscriptions.get(shop_id), uow.invitations.pending_for_shop(shop_id)
            )


@dataclass(frozen=True)
class CreateShopForOwner:
    """Open a shop and invite its owner: Business plan (every feature, no limit) for the trial length."""

    uow: UowFactory
    clock: Clock
    ttl_days: int = 7

    def __call__(
        self,
        operator: Operator,
        *,
        name: str,
        country: str,
        owner_email: str,
        currency: Currency | None = None,
        trial_days: int = TRIAL_DAYS,
        plan: Plan = Plan.BUSINESS,
        product_types: list[str] | None = None,
    ) -> tuple[ShopOverview, Invitation]:
        operator.require_admin()
        now = self.clock.now()
        shop = Shop.open_for_owner(
            name=name,
            country=country,
            currency=currency,
            slug=unique_slug(self.uow, name),
            product_types=product_types,
        )
        subscription = Subscription.start_trial(shop.id, shop.market, now, days=trial_days)
        if plan is not Plan.STARTER:
            # a paid plan has a period, not a trial: the admin grants it for the length of the trial
            subscription.change(
                now=now, plan=plan, period_start=now, period_end=now + timedelta(days=trial_days)
            )
        invitation = Invitation.create(
            shop=shop,
            email=owner_email,
            role=Role.OWNER,
            invited_by=operator.user_id,
            now=now,
            ttl_days=self.ttl_days,
        )
        with self.uow(shop.id) as uow:
            uow.shops.add(shop)
            uow.subscriptions.add(subscription)
            uow.invitations.add(invitation)
            uow.commit()
        return ShopOverview(shop, subscription, [invitation]), invitation


@dataclass(frozen=True)
class ChangeSubscription:
    uow: UowFactory
    clock: Clock

    def __call__(
        self,
        operator: Operator,
        shop_id: UUID,
        *,
        expected_version: int | None,
        plan: Plan | None = None,
        trial_ends_at: datetime | None = None,
        period_start: datetime | None = None,
        period_end: datetime | None = None,
        features: dict[Feature, bool | None] | None = None,
        spi: tuple[bool, str | None] | None = None,
        stripe: tuple[bool, str | None] | None = None,
    ) -> ShopOverview:
        operator.require_admin()
        now = self.clock.now()
        with self.uow(shop_id) as uow:
            shop = uow.shops.get(shop_id)
            if shop is None:
                raise NotFound("shop not found")
            subscription = uow.subscriptions.get(shop_id)
            is_new = subscription is None
            subscription = subscription or Subscription(shop_id=shop_id, market=shop.market)
            if expected_version is not None and expected_version != subscription.version:
                raise VersionConflict(f"subscription was modified (current version {subscription.version})")
            subscription.change(
                now=now,
                plan=plan,
                trial_ends_at=trial_ends_at,
                period_start=period_start,
                period_end=period_end,
                features=features,
                spi=spi,
                stripe=stripe,
            )
            (uow.subscriptions.add if is_new else uow.subscriptions.save)(subscription)
            uow.commit()
            return ShopOverview(shop, subscription, uow.invitations.pending_for_shop(shop_id))


@dataclass(frozen=True)
class RepublishShops:
    """Operations: emit account.shop.updated.v1 and account.subscription.changed.v1 for every shop, so a
    new or rebuilt consumer (marketing, catalog) gets names, currencies and plan features. Consumers are
    idempotent."""

    uow: UowFactory
    clock: Clock

    def __call__(self) -> int:
        with self.uow(system=True) as uow:
            shop_ids = [s.id for s in uow.shops.all()]
        now = self.clock.now()
        for shop_id in shop_ids:
            with self.uow(shop_id) as uow:
                shop = uow.shops.get(shop_id)
                if shop:
                    shop.republish()
                    uow.shops.save(shop)
                subscription = uow.subscriptions.get(shop_id)
                if subscription:
                    subscription.change(now=now)
                    uow.subscriptions.save(subscription)
                uow.commit()
        return len(shop_ids)
