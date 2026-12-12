"""Owners renew their plan online (SPI in the UEMOA, Stripe elsewhere): a paid payment extends the period
and reopens a shop blocked for non-payment. Platform admins record payments received another way."""

from __future__ import annotations

from dataclasses import dataclass, field
from uuid import UUID

from gnango_kernel.clock import Clock, SystemClock
from gnango_kernel.errors import DomainError, NotFound, PermissionDenied
from gnango_kernel.ids import new_id
from gnango_kernel.markets import Market
from gnango_kernel.money import Currency, Money
from gnango_kernel.permissions import Actor, Permission

from account.application.integrations import Operator
from account.application.ports import PaymentGateway, UowFactory
from account.domain.billing import (
    MONTHLY_PRICES,
    PaymentMethod,
    SubscriptionPayment,
    price,
)
from account.domain.subscriptions import Plan, Subscription, SuspensionReason


class PaymentProviderUnavailable(DomainError):
    code = "PAYMENT_PROVIDER_UNAVAILABLE"


@dataclass(frozen=True)
class Billing:
    subscription: Subscription
    currency: Currency
    method: PaymentMethod  # how this shop pays online, by market
    online: bool  # the payment provider is configured
    prices: dict[Plan, Money]  # monthly, in the shop's currency
    payments: list[SubscriptionPayment]


def _online_method(market: Market) -> PaymentMethod:
    return PaymentMethod.SPI if market is Market.UEMOA else PaymentMethod.STRIPE


@dataclass(frozen=True)
class GetBilling:
    uow: UowFactory
    gateway: PaymentGateway

    def __call__(self, actor: Actor) -> Billing:
        actor.require(Permission.BILLING_MANAGE)
        with self.uow(actor.shop_id) as uow:
            shop = uow.shops.get(actor.shop_id)
            subscription = uow.subscriptions.get(actor.shop_id)
            if shop is None or subscription is None:
                raise NotFound("this shop has no subscription")
            payments = uow.payments.for_shop(actor.shop_id)
        method = _online_method(shop.market)
        return Billing(
            subscription,
            shop.currency,
            method,
            self.gateway.available(method),
            {
                plan: prices[shop.currency]
                for plan, prices in MONTHLY_PRICES.items()
                if shop.currency in prices
            },
            payments,
        )


@dataclass(frozen=True)
class StartOnlinePayment:
    uow: UowFactory
    gateway: PaymentGateway
    clock: Clock = field(default_factory=SystemClock)

    def __call__(self, actor: Actor, *, plan: Plan, months: int) -> SubscriptionPayment:
        actor.require(Permission.BILLING_MANAGE)
        with self.uow(actor.shop_id) as uow:
            shop = uow.shops.get(actor.shop_id)
            if shop is None:
                raise NotFound("shop not found")
            method = _online_method(shop.market)
            if not self.gateway.available(method):
                raise PaymentProviderUnavailable(
                    f"online payment by {method} is not available yet: contact Gnango to pay another way"
                )
            payment = SubscriptionPayment.online(
                id=new_id(),
                shop_id=shop.id,
                plan=plan,
                months=months,
                amount=price(plan, shop.currency, months),
                method=method,
                now=self.clock.now(),
                by=actor.user_id,
            )
            checkout = self.gateway.start(payment, shop_name=shop.name)
            payment.started(provider_ref=checkout.provider_ref, checkout_url=checkout.checkout_url)
            uow.payments.add(payment)
            uow.commit()
        return payment


@dataclass(frozen=True)
class ConfirmPayment:
    """The provider reports the outcome (webhook, or the sandbox page in dev). Idempotent."""

    uow: UowFactory
    clock: Clock = field(default_factory=SystemClock)

    def __call__(self, shop_id: UUID, payment_id: UUID, *, paid: bool) -> SubscriptionPayment:
        now = self.clock.now()
        with self.uow(shop_id) as uow:
            payment = uow.payments.get(payment_id)
            if payment is None or payment.shop_id != shop_id:
                raise NotFound("payment not found")
            if not paid:
                payment.fail()
                uow.payments.save(payment)
                uow.commit()
                return payment
            if payment.confirm(now):
                subscription = uow.subscriptions.get(shop_id)
                if subscription is None:
                    raise NotFound("this shop has no subscription")
                subscription.apply_payment(now=now, plan=payment.plan, months=payment.months)
                uow.subscriptions.save(subscription)
                uow.payments.save(payment)
                uow.commit()
        return payment


@dataclass(frozen=True)
class SandboxOutcome:
    """Dev only: the owner plays the payment provider on the sandbox checkout page."""

    confirm: ConfirmPayment
    enabled: bool

    def __call__(self, actor: Actor, payment_id: UUID, *, paid: bool) -> SubscriptionPayment:
        if not self.enabled:
            raise NotFound("the payment sandbox is off")
        actor.require(Permission.BILLING_MANAGE)
        return self.confirm(actor.shop_id, payment_id, paid=paid)


# -- platform admins ----------------------------------------------------------------------------------------
@dataclass(frozen=True)
class SuspendShop:
    uow: UowFactory
    clock: Clock

    def __call__(
        self, operator: Operator, shop_id: UUID, *, reason: SuspensionReason, note: str | None
    ) -> Subscription:
        operator.require_admin()
        with self.uow(shop_id) as uow:
            subscription = uow.subscriptions.get(shop_id)
            if subscription is None:
                raise NotFound("shop not found")
            subscription.suspend(now=self.clock.now(), by=operator.user_id, reason=reason, note=note)
            uow.subscriptions.save(subscription)
            uow.commit()
        return subscription


@dataclass(frozen=True)
class ReinstateShop:
    uow: UowFactory
    clock: Clock

    def __call__(self, operator: Operator, shop_id: UUID) -> Subscription:
        operator.require_admin()
        with self.uow(shop_id) as uow:
            subscription = uow.subscriptions.get(shop_id)
            if subscription is None:
                raise NotFound("shop not found")
            subscription.reinstate(now=self.clock.now(), by=operator.user_id)
            uow.subscriptions.save(subscription)
            uow.commit()
        return subscription


@dataclass(frozen=True)
class RecordPayment:
    """Money received outside the app (cash, transfer, mobile money…): extends the plan, reopens the shop."""

    uow: UowFactory
    clock: Clock

    def __call__(
        self,
        operator: Operator,
        shop_id: UUID,
        *,
        plan: Plan,
        months: int,
        method: PaymentMethod,
        amount: Money | None,
        reference: str | None,
    ) -> SubscriptionPayment:
        operator.require_admin()
        now = self.clock.now()
        with self.uow(shop_id) as uow:
            shop = uow.shops.get(shop_id)
            subscription = uow.subscriptions.get(shop_id)
            if shop is None or subscription is None:
                raise NotFound("shop not found")
            if amount is not None and amount.currency is not shop.currency:
                raise PermissionDenied(f"this shop pays in {shop.currency}")
            payment = SubscriptionPayment.received(
                id=new_id(),
                shop_id=shop_id,
                plan=plan,
                months=months,
                amount=amount or price(plan, shop.currency, months),
                method=method,
                reference=reference,
                now=now,
                by=operator.user_id,
            )
            subscription.apply_payment(now=now, plan=plan, months=months)
            uow.payments.add(payment)
            uow.subscriptions.save(subscription)
            uow.commit()
        return payment


@dataclass(frozen=True)
class ListPayments:
    uow: UowFactory

    def __call__(self, operator: Operator, shop_id: UUID) -> list[SubscriptionPayment]:
        operator.require_admin()
        with self.uow(shop_id) as uow:
            return uow.payments.for_shop(shop_id)
