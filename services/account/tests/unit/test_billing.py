from datetime import UTC, datetime

import pytest
from account.domain.billing import (
    PaymentMethod,
    PaymentRuleViolated,
    PaymentStatus,
    SubscriptionPayment,
    price,
)
from account.domain.subscriptions import Plan
from gnango_kernel.ids import new_id
from gnango_kernel.money import Currency, Money

NOW = datetime(2026, 12, 4, tzinfo=UTC)


def test_prices_are_monthly_in_the_shop_currency():
    assert price(Plan.STANDARD, Currency.XOF, 12) == Money.of(180000, Currency.XOF)
    assert price(Plan.BUSINESS, Currency.EUR, 2).currency is Currency.EUR
    with pytest.raises(PaymentRuleViolated):
        price(Plan.STARTER, Currency.XOF, 1)


def test_a_received_payment_is_paid_at_once_and_announced():
    p = SubscriptionPayment.received(
        id=new_id(),
        shop_id=new_id(),
        plan=Plan.STANDARD,
        months=1,
        amount=Money.of(15000, Currency.XOF),
        method=PaymentMethod.MOBILE_MONEY,
        reference=" OM-88213 ",
        now=NOW,
        by=new_id(),
    )
    assert p.status is PaymentStatus.PAID and p.paid_at == NOW and p.reference == "OM-88213"
    assert p.pull_events()[0].payload()["amount_minor"] == 15000


def test_an_online_payment_is_confirmed_once_even_if_the_provider_calls_twice():
    p = SubscriptionPayment.online(
        id=new_id(),
        shop_id=new_id(),
        plan=Plan.BUSINESS,
        months=3,
        amount=price(Plan.BUSINESS, Currency.XOF, 3),
        method=PaymentMethod.SPI,
        now=NOW,
        by=new_id(),
    )
    assert p.status is PaymentStatus.PENDING
    assert p.confirm(NOW) is True and p.confirm(NOW) is False
    with pytest.raises(PaymentRuleViolated):
        SubscriptionPayment.online(
            id=new_id(),
            shop_id=new_id(),
            plan=Plan.BUSINESS,
            months=1,
            amount=price(Plan.BUSINESS, Currency.XOF, 1),
            method=PaymentMethod.CASH,
            now=NOW,
            by=new_id(),
        )
