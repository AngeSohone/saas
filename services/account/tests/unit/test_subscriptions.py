from datetime import UTC, datetime, timedelta

import pytest
from account.domain.subscriptions import (
    Feature,
    Plan,
    PlanLimitReached,
    Status,
    Subscription,
    SubscriptionRuleViolated,
    SuspensionReason,
    add_months,
)
from gnango_kernel.ids import new_id
from gnango_kernel.markets import Market

NOW = datetime(2026, 12, 4, tzinfo=UTC)


def trial(market=Market.UEMOA, days=30):
    return Subscription.start_trial(new_id(), market, NOW, days=days)


SOCIAL = {Feature.SOCIAL_SHARE, Feature.SOCIAL_FACEBOOK, Feature.SOCIAL_WHATSAPP, Feature.SOCIAL_TIKTOK}


def test_starter_demo_lasts_its_trial_then_the_shop_is_blocked():
    sub = trial()
    assert sub.status(NOW) is Status.TRIAL and sub.ends_at() == NOW + timedelta(days=30)
    assert sub.features(NOW) == SOCIAL and not sub.blocked(NOW)  # the demo offers every social network
    later = NOW + timedelta(days=31)
    assert sub.status(later) is Status.EXPIRED and sub.blocked(later) and sub.features(later) == set()
    assert sub.pull_events()[0].payload()["status"] == "trial"


def test_paid_plans_need_a_period_and_grant_their_features():
    sub = trial()
    with pytest.raises(SubscriptionRuleViolated):
        sub.change(now=NOW, plan=Plan.STANDARD)  # no end of period
    sub.change(now=NOW, plan=Plan.STANDARD, period_start=NOW, period_end=NOW + timedelta(days=365))
    assert sub.status(NOW) is Status.ACTIVE
    assert {Feature.SOCIAL_FACEBOOK, Feature.SOCIAL_WHATSAPP} <= sub.features(NOW)
    assert Feature.SOCIAL_TIKTOK not in sub.features(NOW)
    sub.change(now=NOW, plan=Plan.BUSINESS)
    assert Feature.SOCIAL_TIKTOK in sub.features(NOW)
    with pytest.raises(SubscriptionRuleViolated):
        sub.change(now=NOW, period_start=NOW, period_end=NOW - timedelta(days=1))


def test_admin_overrides_switch_one_feature_for_one_shop():
    sub = trial()
    sub.change(now=NOW, features={Feature.SOCIAL_TIKTOK: False, Feature.SOCIAL_SHARE: False})
    assert sub.features(NOW) == SOCIAL - {Feature.SOCIAL_TIKTOK, Feature.SOCIAL_SHARE}
    sub.change(now=NOW, features={Feature.SOCIAL_TIKTOK: None, Feature.SOCIAL_SHARE: None})
    assert sub.features(NOW) == SOCIAL


def test_payments_follow_the_market_and_need_the_shop_account():
    uemoa = trial(Market.UEMOA)
    uemoa.change(now=NOW, plan=Plan.STANDARD, period_end=NOW + timedelta(days=30))
    assert Feature.PAYMENTS_SPI not in uemoa.features(NOW)  # plan allows it, account not enabled yet
    with pytest.raises(SubscriptionRuleViolated):
        uemoa.change(now=NOW, spi=(True, None))
    uemoa.change(now=NOW, spi=(True, "MERCH-SN-0042"))
    assert Feature.PAYMENTS_SPI in uemoa.features(NOW)
    with pytest.raises(SubscriptionRuleViolated):  # ADR-0010
        uemoa.change(now=NOW, stripe=(True, "acct_1AbCdEfGhIj"))

    europe = trial(Market.EUROPE)
    with pytest.raises(SubscriptionRuleViolated):
        europe.change(now=NOW, stripe=(True, "not-an-account"))
    europe.change(now=NOW, stripe=(True, "acct_1AbCdEfGhIj"), features={Feature.PAYMENTS_STRIPE: True})
    assert Feature.PAYMENTS_STRIPE in europe.features(NOW)  # Starter + admin override + account
    with pytest.raises(SubscriptionRuleViolated):
        europe.change(now=NOW, spi=(True, "MERCH"))


def test_user_limit_of_the_plan():
    sub = trial()
    sub.check_users(1)
    with pytest.raises(PlanLimitReached):
        sub.check_users(2)
    sub.change(now=NOW, plan=Plan.BUSINESS, period_end=NOW + timedelta(days=30))
    sub.check_users(500)


def test_owner_payout_account_waits_for_the_owner_to_confirm_the_emailed_link():
    owner = new_id()
    sub = trial(Market.UEMOA)
    sub.pull_events()
    secret = sub.submit_payout_account(now=NOW, by=owner, account_id=" MERCH-CI-0042 ")
    p = sub.payments
    assert secret and sub.payout_provider == "spi" and p.spi_merchant_id == "MERCH-CI-0042"
    assert p.spi_pending and not p.spi_enabled and "payments.spi" not in sub.features(NOW)
    assert secret not in (p.confirm_hash or "")  # only a digest is kept
    event = next(e for e in sub.pull_events() if e.TYPE != "account.subscription.changed.v1").payload()
    assert event["provider"] == "spi" and event["account_hint"] == "…0042"  # never the full id

    with pytest.raises(SubscriptionRuleViolated):
        sub.confirm_payout_account(now=NOW, secret="wrong")
    with pytest.raises(SubscriptionRuleViolated):
        sub.confirm_payout_account(now=NOW + timedelta(hours=25), secret=secret)  # too late
    sub.confirm_payout_account(now=NOW + timedelta(hours=1), secret=secret)
    assert p.spi_enabled and not p.spi_pending and "payments.spi" in sub.features(NOW)
    with pytest.raises(SubscriptionRuleViolated):
        sub.confirm_payout_account(now=NOW, secret=secret)  # one use

    assert sub.submit_payout_account(now=NOW, by=owner, account_id="MERCH-CI-0042") is None  # unchanged
    assert sub.submit_payout_account(now=NOW, by=owner, account_id="MERCH-CI-9999")  # a new one: paused again
    assert not p.spi_enabled and p.spi_pending
    # without a mailbox to ask, it is active at once
    assert (
        sub.submit_payout_account(now=NOW, by=owner, account_id="MERCH-CI-1111", confirmation=False) is None
    )
    assert p.spi_enabled and not p.spi_pending


def test_shops_outside_the_uemoa_enter_a_stripe_connected_account():
    sub = trial(Market.EUROPE)
    assert sub.payout_provider == "stripe"
    with pytest.raises(SubscriptionRuleViolated):
        sub.submit_payout_account(now=NOW, by=new_id(), account_id="MERCH-FR-1")
    sub.submit_payout_account(now=NOW, by=new_id(), account_id="acct_1A2b3C4d5E")
    assert sub.payments.stripe_pending and sub.payments.stripe_account_id == "acct_1A2b3C4d5E"


def paid(sub, months=12):
    sub.change(now=NOW, plan=Plan.STANDARD, period_start=NOW, period_end=add_months(NOW, months))
    return sub


def test_an_expired_paid_plan_blocks_the_shop_automatically():
    sub = paid(trial(), months=1)
    assert not sub.blocked(NOW)
    assert sub.blocked(add_months(NOW, 1)) and sub.status(add_months(NOW, 1)) is Status.EXPIRED


def test_admin_suspension_blocks_the_shop_and_reinstating_reopens_it():
    sub = paid(trial())
    admin = new_id()
    sub.suspend(now=NOW, by=admin, reason=SuspensionReason.OTHER, note="  fraude signalée ")
    assert sub.status(NOW) is Status.SUSPENDED and sub.blocked(NOW) and sub.features(NOW) == set()
    assert sub.suspension.note == "fraude signalée"
    types = [e.TYPE for e in sub.pull_events()]
    assert "account.shop.suspended.v1" in types and types[-1] == "account.subscription.changed.v1"
    sub.reinstate(now=NOW, by=admin)
    assert sub.status(NOW) is Status.ACTIVE


def test_a_payment_extends_the_period_and_lifts_only_a_non_payment_suspension():
    sub = paid(trial(), months=1)
    later = add_months(NOW, 2)  # expired a month ago
    sub.suspend(now=later, by=new_id(), reason=SuspensionReason.NON_PAYMENT)
    sub.apply_payment(now=later, plan=Plan.STANDARD, months=3)
    assert sub.status(later) is Status.ACTIVE and sub.period_start == later
    assert sub.period_end == add_months(later, 3)  # starts again today, not from the old end

    sub.apply_payment(now=later, plan=Plan.BUSINESS, months=1)  # still running: extends the period
    assert sub.period_end == add_months(later, 4) and sub.plan is Plan.BUSINESS

    sub.suspend(now=later, by=new_id(), reason=SuspensionReason.OTHER)
    sub.apply_payment(now=later, plan=Plan.BUSINESS, months=1)
    assert sub.status(later) is Status.SUSPENDED  # fraud, abuse…: only an admin lifts it


def test_payments_need_a_paid_plan_and_1_to_24_months():
    sub = trial()
    with pytest.raises(SubscriptionRuleViolated):
        sub.apply_payment(now=NOW, plan=Plan.STARTER, months=1)
    with pytest.raises(SubscriptionRuleViolated):
        sub.apply_payment(now=NOW, plan=Plan.STANDARD, months=25)


def test_months_are_added_on_the_calendar():
    assert add_months(datetime(2027, 1, 31, tzinfo=UTC), 1) == datetime(2027, 2, 28, tzinfo=UTC)
    assert add_months(datetime(2028, 1, 31, tzinfo=UTC), 1) == datetime(2028, 2, 29, tzinfo=UTC)
    assert add_months(datetime(2026, 12, 4, tzinfo=UTC), 12) == datetime(2027, 12, 4, tzinfo=UTC)


def test_every_plan_including_the_starter_demo_takes_online_payments_once_the_owner_gives_the_account():
    for market, feature in (
        (Market.UEMOA, "payments.spi"),
        (Market.EUROPE, "payments.stripe"),
    ):
        sub = trial(market)
        assert sub.plan is Plan.STARTER
        secret = sub.submit_payout_account(
            now=NOW, by=new_id(), account_id="MERCH-0042" if feature.endswith("spi") else "acct_1A2b3C4d5E"
        )
        assert feature not in sub.features(NOW)  # nothing before the owner confirms
        sub.confirm_payout_account(now=NOW, secret=str(secret))
        assert feature in sub.features(NOW)
