"""Against a real PostgreSQL (Podman): migrations, repositories, RLS isolation, outbox."""

import pytest
from account.application import use_cases as uc
from account.infrastructure.sql import sql_uow_factory
from account.interfaces.cli import MIGRATIONS
from gnango_db.base import make_engine
from gnango_db.migrations import upgrade_head
from gnango_kernel.errors import PermissionDenied
from gnango_kernel.ids import new_id
from gnango_kernel.permissions import Actor, Role
from gnango_messaging.tables import OutboxMessage
from gnango_testing.containers import service_database
from sqlmodel import Session, select

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def engine(pg_server_url):
    url = service_database(pg_server_url, "account")
    upgrade_head(MIGRATIONS, url)
    engine = make_engine(url)
    yield engine
    engine.dispose()


def test_shop_roundtrip_and_events_land_in_the_outbox(engine):
    uow = sql_uow_factory(engine)
    awa = new_id()
    shop = uc.CreateShop(uow)(user_id=awa, email="user-test@example.com", name="Boutique Awa", country="CI")
    updated = uc.UpdateShop(uow)(
        Actor.for_role(awa, shop.id, Role.OWNER), expected_version=1, name="Chez Awa"
    )
    assert updated.version == 2
    assert uc.GetShop(uow)(Actor.for_role(awa, shop.id, Role.OWNER)).name == "Chez Awa"

    with Session(engine) as s:
        types = [
            m.routing_key
            for m in s.exec(select(OutboxMessage).order_by(OutboxMessage.dt_created)).all()
            if m.envelope["shopid"] == str(shop.id)
        ]
    assert types == [
        "account.shop.created.v1",
        "account.member.added.v1",
        "account.subscription.changed.v1",
        "account.shop.updated.v1",
    ]


def test_row_level_security_isolates_shops(engine):
    uow = sql_uow_factory(engine)
    awa, kofi = new_id(), new_id()
    shop_a = uc.CreateShop(uow)(user_id=awa, email="user-test@example.com", name="A", country="SN")
    shop_b = uc.CreateShop(uow)(user_id=kofi, email="kofi@example.com", name="B", country="TG")

    with uow(shop_a.id) as scoped:  # session scoped to shop A cannot even see shop B
        assert scoped.shops.get(shop_b.id) is None
        assert scoped.shops.get(shop_a.id) is not None
    with uow(None) as unscoped:  # no shop context: fail closed
        assert unscoped.shops.get(shop_a.id) is None

    with pytest.raises(PermissionDenied):
        uc.Authorize(uow)(user_id=awa, shop_id=shop_b.id)
    assert [s.id for s, _ in uc.ListMyShops(uow)(kofi)] == [shop_b.id]


def test_invitation_accept_across_tenant_lookup(engine):
    from datetime import UTC, datetime

    from gnango_kernel.clock import FixedClock

    uow = sql_uow_factory(engine)
    clock = FixedClock(datetime.now(UTC))
    awa, moussa = new_id(), new_id()
    shop = uc.CreateShop(uow)(user_id=awa, email="user-test@example.com", name="Boutique", country="ML")
    inv = uc.InviteMember(uow, clock)(
        Actor.for_role(awa, shop.id, Role.OWNER), email="moussa@example.com", role=Role.VENDOR
    )
    uc.AcceptInvitation(uow, clock)(
        token=inv.token, user_id=moussa, email="moussa@example.com", email_verified=True
    )
    assert uc.Authorize(uow)(user_id=moussa, shop_id=shop.id).role is Role.VENDOR


def test_platform_integrations_store_only_ciphertext(engine):
    from datetime import UTC, datetime

    from account.application.integrations import ConfigureIntegration, LoadCredentials, Operator
    from account.domain.integrations import Provider
    from account.infrastructure.secrets import FernetSecretBox
    from account.infrastructure.tables import PlatformIntegrationRow
    from cryptography.fernet import Fernet
    from gnango_kernel.clock import FixedClock

    uow, box = sql_uow_factory(engine), FernetSecretBox([Fernet.generate_key().decode()])
    configure = ConfigureIntegration(uow, box, FixedClock(datetime(2026, 12, 4, tzinfo=UTC)))
    admin = Operator(new_id(), is_admin=True)
    configure(
        admin,
        "whatsapp",
        expected_version=None,
        settings={"business_account_id": "102030405060", "phone_number_id": "908070605040"},
        secrets={
            "access_token": "EAAGtokenvalue1234",
            "app_secret": "a" * 32,
            "webhook_verify_token": "verify-me-123",
        },
        enabled=True,
    )
    with Session(engine) as s:
        row = s.get(PlatformIntegrationRow, "whatsapp")
        raw = str(row.secrets)
        outbox = [m.routing_key for m in s.exec(select(OutboxMessage)).all()]
    assert "EAAGtokenvalue1234" not in raw and row.secrets["access_token"]["hint"] == "…1234"
    assert "account.platform_integration.configured.v1" in outbox
    assert LoadCredentials(uow, box)(Provider.WHATSAPP)["access_token"] == "EAAGtokenvalue1234"


def test_subscriptions_are_tenant_rows_listed_by_admins(engine):
    from account.application.integrations import Operator
    from account.application.platform_shops import CreateShopForOwner, ListShops
    from account.domain.subscriptions import Plan
    from gnango_kernel.clock import SystemClock

    uow = sql_uow_factory(engine)
    admin = Operator(new_id(), is_admin=True)
    overview, _ = CreateShopForOwner(uow, SystemClock())(
        admin, name="Chez Fatou", country="TG", owner_email="f@x.tg", plan=Plan.STARTER
    )
    listed = {o.shop.id: o for o in ListShops(uow)(admin)}
    assert listed[overview.shop.id].subscription.plan.value == "starter"
    assert listed[overview.shop.id].pending_invitations[0].email == "f@x.tg"
    with uow(new_id()) as other:  # another tenant sees nothing
        assert other.subscriptions.get(overview.shop.id) is None


def test_suspension_and_payments_roundtrip_under_rls(engine):
    from account.application.billing import RecordPayment, SuspendShop
    from account.application.integrations import Operator
    from account.application.platform_shops import CreateShopForOwner
    from account.domain.billing import PaymentMethod, PaymentStatus
    from account.domain.subscriptions import Plan, Status, SuspensionReason
    from gnango_kernel.clock import SystemClock

    uow = sql_uow_factory(engine)
    admin = Operator(new_id(), is_admin=True)
    clock = SystemClock()
    overview, _ = CreateShopForOwner(uow, clock)(admin, name="Chez Koffi", country="BJ", owner_email="k@x.bj")
    shop_id = overview.shop.id

    SuspendShop(uow, clock)(admin, shop_id, reason=SuspensionReason.NON_PAYMENT, note="Novembre impayé")
    with uow(shop_id) as u:
        sub = u.subscriptions.get(shop_id)
        assert sub.status(clock.now()) is Status.SUSPENDED and sub.suspension.note == "Novembre impayé"

    payment = RecordPayment(uow, clock)(
        admin, shop_id, plan=Plan.STANDARD, months=2, method=PaymentMethod.CASH, amount=None, reference="R-12"
    )
    with uow(shop_id) as u:
        sub = u.subscriptions.get(shop_id)
        assert sub.status(clock.now()) is Status.ACTIVE and sub.suspension is None
        stored = u.payments.for_shop(shop_id)
        assert [p.id for p in stored] == [payment.id] and stored[0].status is PaymentStatus.PAID
        assert stored[0].amount.amount_minor == 30000
    with uow(new_id()) as other:  # another tenant sees no payment
        assert other.payments.get(payment.id) is None


def test_republish_shops_announces_profile_and_plan_again(engine):
    from account.application.integrations import Operator
    from account.application.platform_shops import CreateShopForOwner, RepublishShops
    from gnango_kernel.clock import SystemClock

    uow = sql_uow_factory(engine)
    overview, _ = CreateShopForOwner(uow, SystemClock())(
        Operator(new_id(), is_admin=True), name="Chez Kodjo", country="BJ", owner_email="k@x.bj"
    )
    shop_id = str(overview.shop.id)
    assert RepublishShops(uow, SystemClock())() >= 1
    with Session(engine) as s:
        types = [
            m.routing_key
            for m in s.exec(select(OutboxMessage).order_by(OutboxMessage.dt_created)).all()
            if m.envelope["shopid"] == shop_id
        ]
    assert types[-2:] == ["account.shop.updated.v1", "account.subscription.changed.v1"]


def test_plan_settings_are_stored_and_loaded_back(engine):
    from account.application.integrations import Operator
    from account.application.plans import LoadPlanSettings, PlanChange, UpdatePlan
    from account.domain.billing import MONTHLY_PRICES, reset_prices
    from account.domain.subscriptions import PLANS, Feature, Plan, reset_plans
    from gnango_kernel.money import Currency, Money

    uow = sql_uow_factory(engine)
    try:
        change = PlanChange(
            Plan.STANDARD,
            frozenset({Feature.SOCIAL_SHARE}),
            7,
            None,
            {Currency.XOF: Money(9000, Currency.XOF)},
        )
        UpdatePlan(uow)(Operator(new_id(), True), change)
        reset_plans(), reset_prices()  # a fresh process: back to the shipped plans...
        assert PLANS[Plan.STANDARD].max_users == 5
        LoadPlanSettings(uow)()  # ...then it reads what the admin saved
        assert PLANS[Plan.STANDARD].max_users == 7 and PLANS[Plan.STANDARD].features == {Feature.SOCIAL_SHARE}
        assert MONTHLY_PRICES[Plan.STANDARD] == {Currency.XOF: Money(9000, Currency.XOF)}
    finally:
        reset_plans(), reset_prices()
