"""Plan limits edited by an admin reach the shops on that plan (catalog enforces them from the event)."""

from datetime import UTC, datetime

import pytest
from account.application.integrations import Operator
from account.application.plans import PlanChange, UpdatePlan, apply
from account.domain.billing import reset_prices
from account.domain.subscriptions import PLAN_DEFAULTS, PLANS, Plan, Subscription, reset_plans
from account.infrastructure.memory import InMemoryAccountUow
from gnango_kernel.clock import FixedClock
from gnango_kernel.ids import new_id
from gnango_kernel.markets import Market

NOW = datetime(2026, 12, 29, tzinfo=UTC)
ADMIN = Operator(new_id(), is_admin=True)


@pytest.fixture(autouse=True)
def shipped_plans():
    yield
    reset_plans(), reset_prices()


def test_the_shipped_plans_limit_photo_storage():
    assert PLANS[Plan.STARTER].max_products == 200 and PLANS[Plan.STARTER].max_storage_mb == 1024
    assert PLANS[Plan.STANDARD].max_storage_mb == 5120
    assert PLANS[Plan.BUSINESS].max_storage_mb == 20480


def test_new_limits_of_a_plan_are_announced_to_every_shop_on_it():
    uow = InMemoryAccountUow()
    starter, business = new_id(), new_id()
    trial = Subscription.start_trial(starter, Market.UEMOA, NOW)
    paid = Subscription(shop_id=business, market=Market.UEMOA)
    paid.change(now=NOW, plan=Plan.BUSINESS, period_start=NOW, period_end=datetime(2027, 1, 29, tzinfo=UTC))
    for subscription in (trial, paid):
        subscription.pull_events()  # already announced when the shops opened
        uow.subscriptions.add(subscription)
    before = len(uow.published)

    change = PlanChange(
        plan=Plan.STARTER,
        features=PLANS[Plan.STARTER].features,
        max_users=2,
        max_products=50,
        prices={},
        max_storage_mb=300,
    )
    UpdatePlan(uow, FixedClock(NOW))(ADMIN, change)

    announced = [e for e in uow.published[before:] if e.TYPE == "account.subscription.changed.v1"]
    assert [e.shop_id for e in announced] == [starter]  # the Business shop is not on the edited plan
    assert announced[0].max_products == 50 and announced[0].max_storage_mb == 300


def test_plan_settings_saved_before_the_storage_limit_keep_the_shipped_one():
    apply(Plan.STANDARD, {"features": [], "max_users": 3, "max_products": None})
    assert PLANS[Plan.STANDARD].max_users == 3
    assert PLANS[Plan.STANDARD].max_storage_mb == PLAN_DEFAULTS[Plan.STANDARD].max_storage_mb
    apply(Plan.STANDARD, {"features": [], "max_users": 3, "max_products": None, "max_storage_mb": None})
    assert PLANS[Plan.STANDARD].max_storage_mb is None  # an admin's "unlimited" is kept
