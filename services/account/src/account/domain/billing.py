"""Subscription payments: what a shop pays Gnango for its plan.

Recorded by a platform admin when the money arrived another way (cash, bank transfer, mobile money…), or
paid online by the owner (SPI in the UEMOA, Stripe elsewhere) and confirmed by the payment provider. A paid
payment extends the shop's period and reopens a shop blocked for non-payment (`Subscription.apply_payment`).

Prices are per month and per currency. The figures below are the defaults: a platform admin edits them
(plan_settings), which replaces them for the running process (see application/plans.py).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from uuid import UUID

from gnango_kernel.errors import DomainError
from gnango_kernel.events import AggregateRoot
from gnango_kernel.money import Currency, Money

from account.domain.events import SubscriptionPaid
from account.domain.subscriptions import Plan


class PaymentRuleViolated(DomainError):
    code = "PAYMENT_RULE_VIOLATED"


class PaymentMethod(StrEnum):
    SPI = "spi"
    STRIPE = "stripe"
    MOBILE_MONEY = "mobile_money"
    BANK_TRANSFER = "bank_transfer"
    CASH = "cash"


ONLINE = frozenset({PaymentMethod.SPI, PaymentMethod.STRIPE})


class PaymentStatus(StrEnum):
    PENDING = "pending"  # online payment started, waiting for the provider
    PAID = "paid"
    FAILED = "failed"


#: monthly price (defaults; edited in the admin)
MONTHLY_PRICES: dict[Plan, dict[Currency, Money]] = {
    Plan.STANDARD: {
        Currency.XOF: Money.of(15000, Currency.XOF),
        Currency.EUR: Money.of("24.90", Currency.EUR),
        Currency.USD: Money.of("27.90", Currency.USD),
    },
    Plan.BUSINESS: {
        Currency.XOF: Money.of(35000, Currency.XOF),
        Currency.EUR: Money.of("54.90", Currency.EUR),
        Currency.USD: Money.of("59.90", Currency.USD),
    },
}

DEFAULT_MONTHLY_PRICES = {plan: dict(by_currency) for plan, by_currency in MONTHLY_PRICES.items()}


def configure_prices(plan: Plan, prices: dict[Currency, Money]) -> None:
    """Replace a plan's monthly prices (an admin edited them); an empty dict removes them."""
    if prices:
        MONTHLY_PRICES[plan] = dict(prices)
    else:
        MONTHLY_PRICES.pop(plan, None)


def reset_prices() -> None:
    MONTHLY_PRICES.clear()
    MONTHLY_PRICES.update({plan: dict(by_currency) for plan, by_currency in DEFAULT_MONTHLY_PRICES.items()})


def price(plan: Plan, currency: Currency, months: int) -> Money:
    monthly = MONTHLY_PRICES.get(plan, {}).get(currency)
    if monthly is None:
        raise PaymentRuleViolated(f"no price for the {plan} plan in {currency}", field="plan")
    return Money(monthly.amount_minor * months, currency)


@dataclass(eq=False)
class SubscriptionPayment(AggregateRoot):
    id: UUID
    shop_id: UUID
    plan: Plan
    months: int
    amount: Money
    method: PaymentMethod
    status: PaymentStatus
    created_at: datetime
    created_by: UUID
    reference: str | None = None  # receipt / transfer reference typed by the admin
    provider_ref: str | None = None  # id at the payment provider (online)
    checkout_url: str | None = None
    paid_at: datetime | None = None
    version: int = 0

    @staticmethod
    def _check(plan: Plan, months: int, amount: Money) -> None:
        if plan is Plan.STARTER:
            raise PaymentRuleViolated("the Starter demo is free", field="plan")
        if not 1 <= months <= 24:
            raise PaymentRuleViolated("pay for 1 to 24 months", field="months")
        if amount.amount_minor <= 0:
            raise PaymentRuleViolated("the amount must be positive", field="amount")

    @classmethod
    def received(
        cls,
        *,
        id: UUID,
        shop_id: UUID,
        plan: Plan,
        months: int,
        amount: Money,
        method: PaymentMethod,
        reference: str | None,
        now: datetime,
        by: UUID,
    ) -> SubscriptionPayment:
        """An admin records money already received."""
        cls._check(plan, months, amount)
        ref = (reference or "").strip() or None
        if ref and len(ref) > 120:
            raise PaymentRuleViolated("the reference is limited to 120 characters", field="reference")
        payment = cls(
            id, shop_id, plan, months, amount, method, PaymentStatus.PENDING, now, by, reference=ref
        )
        payment._paid(now)
        return payment

    @classmethod
    def online(
        cls,
        *,
        id: UUID,
        shop_id: UUID,
        plan: Plan,
        months: int,
        amount: Money,
        method: PaymentMethod,
        now: datetime,
        by: UUID,
    ) -> SubscriptionPayment:
        """The owner starts paying online; the provider confirms it later."""
        if method not in ONLINE:
            raise PaymentRuleViolated("online payments go through SPI or Stripe", field="method")
        cls._check(plan, months, amount)
        return cls(id, shop_id, plan, months, amount, method, PaymentStatus.PENDING, now, by)

    def started(self, *, provider_ref: str, checkout_url: str) -> None:
        self.provider_ref, self.checkout_url = provider_ref, checkout_url

    def confirm(self, now: datetime) -> bool:
        """The provider says it is paid. False if it already was (webhooks can arrive twice)."""
        if self.status is PaymentStatus.PAID:
            return False
        if self.status is PaymentStatus.FAILED:
            raise PaymentRuleViolated("this payment failed: start a new one")
        self._paid(now)
        return True

    def fail(self) -> None:
        if self.status is PaymentStatus.PENDING:
            self.status = PaymentStatus.FAILED

    def _paid(self, now: datetime) -> None:
        self.status, self.paid_at = PaymentStatus.PAID, now
        self.record(
            SubscriptionPaid(
                shop_id=self.shop_id,
                aggregate_id=self.id,
                aggregate_version=self.version + 1,
                payment_id=self.id,
                plan=self.plan.value,
                months=self.months,
                amount_minor=self.amount.amount_minor,
                currency=self.amount.currency.value,
                method=self.method.value,
            )
        )
