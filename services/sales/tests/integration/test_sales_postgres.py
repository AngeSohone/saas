"""Against a real PostgreSQL (Podman): migrations, the order -> payment -> sale flow, counters, public
token lookups across shops, overdue orders of every shop, RLS and the outbox."""

from datetime import UTC, datetime, timedelta

import pytest
from gnango_db.base import make_engine
from gnango_db.migrations import upgrade_head
from gnango_kernel.clock import FixedClock
from gnango_kernel.ids import new_id
from gnango_kernel.permissions import Actor, Role
from gnango_messaging.tables import OutboxMessage
from gnango_testing.containers import service_database
from sales.application import customers as cu
from sales.application import orders as od
from sales.application import projections as pj
from sales.domain.model import Channel, DeliveryAddress, OrderStatus, PaymentMethod
from sales.infrastructure.gateways import SandboxGateway
from sales.infrastructure.sql import sql_uow_factory
from sales.interfaces.cli import MIGRATIONS
from sqlmodel import Session, select

pytestmark = pytest.mark.integration
NOW = datetime(2026, 12, 6, 9, tzinfo=UTC)
CLOCK = FixedClock(NOW)
GATEWAY = SandboxGateway("http://web")
ADDRESS = DeliveryAddress(line="Rue 12", city="Abidjan")


@pytest.fixture(scope="module")
def engine(pg_server_url):
    url = service_database(pg_server_url, "sales")
    upgrade_head(MIGRATIONS, url)
    engine = make_engine(url)
    yield engine
    engine.dispose()


def _shop(uow, name):
    shop, product, variant = new_id(), new_id(), new_id()

    def ev(type_, data, subject=shop, version=1):
        return {
            "id": str(new_id()),
            "type": type_,
            "shopid": str(shop),
            "subject": str(subject),
            "aggregateversion": version,
            "data": data,
        }

    pj.OnShopChanged(uow)(
        ev("account.shop.updated.v1", {"name": name, "currency": "XOF", "country": "CI", "market": "uemoa"})
    )
    pj.OnSubscriptionChanged(uow)(  # payouts approved: stored and read back through SqlShops
        ev(
            "account.subscription.changed.v1",
            {"status": "active", "features": ["payments.spi"], "ends_at": "2027-12-31T00:00:00+00:00"},
        )
    )
    pj.OnProductChanged(uow)(
        ev(
            "catalog.product.created.v1",
            {
                "name": "Wax",
                "variants": [{"variant_id": str(variant), "prices": [{"amount": 15000, "currency": "XOF"}]}],
            },
            product,
        )
    )
    location = new_id()
    pj.OnStockChanged(uow)(
        ev(
            "inventory.stock.changed.v1",
            {"variant_id": str(variant), "location_id": str(location), "available": 3},
            version=2,
        )
    )
    pj.OnStockChanged(uow)(
        ev(
            "inventory.stock.changed.v1",
            {"variant_id": str(variant), "location_id": str(location), "available": 9},
            version=1,
        )
    )
    return shop, product, variant, ev


def test_orders_payments_sales_and_receipts_persist(engine):
    uow = sql_uow_factory(engine)
    shop, product, variant, ev = _shop(uow, "Boutique Awa")
    other, *_ = _shop(uow, "Autre boutique")
    owner = Actor.for_role(new_id(), shop, Role.OWNER)
    stranger = Actor.for_role(new_id(), other, Role.OWNER)

    page = od.GetStorefront(uow, GATEWAY, CLOCK)(shop, product)
    assert page.variants[0].available  # 3: the late event (version 1, 9 units) was ignored

    order = od.PlaceOrder(uow, GATEWAY, CLOCK)(
        shop,
        variant_id=variant,
        quantity=2,
        phone="0701020304",
        name="Awa",
        channel=Channel.TIKTOK,
        social_handle="@awa",
        delivery=ADDRESS,
    )
    second = od.PlaceOrder(uow, GATEWAY, CLOCK)(
        shop,
        variant_id=variant,
        quantity=1,
        phone="+225 07 01 02 03 04",
        name="Awa",
        channel=Channel.WHATSAPP,
        social_handle=None,
        delivery=ADDRESS,
    )
    assert (order.number, second.number) == ("C-000001", "C-000002")
    pj.OnReservation(uow)(
        ev(
            "inventory.reservation.held.v1",
            {"reference": str(order.id), "expires_at": (NOW + timedelta(minutes=20)).isoformat()},
        )
    )

    payment = od.StartPayment(uow, GATEWAY, CLOCK)(order.token, PaymentMethod.SPI)  # public: found by token
    od.SandboxOutcome(uow, od.ConfirmPayment(uow, CLOCK))(order.token, payment.id, paid=True)
    view = od.GetOrder(uow)(owner, order.id)
    assert view.order.status is OrderStatus.PAID and view.sale is not None
    assert view.sale.receipt_number == "2026-000001" and view.sale.buyer.social_handle == "awa"
    sale, shop_profile = od.GetReceipt(uow)(view.sale.token)
    assert (sale.id, shop_profile.name) == (view.sale.id, "Boutique Awa")

    [customer] = cu.ListCustomers(uow)(owner, q="07 01 02 03 04", after=None, limit=10)
    assert customer.socials == {"tiktok": "awa"} and customer.orders_count == 1
    assert cu.ListCustomers(uow)(owner, q="awa", after=None, limit=10)[0].id == customer.id  # by handle
    assert cu.ListCustomers(uow)(stranger, q=None, after=None, limit=10) == []  # RLS
    assert od.ListOrders(uow)(stranger) == []

    # the second order was never held nor paid: the worker closes it after the deadline, across shops
    assert od.ExpireOrders(uow, FixedClock(NOW + timedelta(minutes=25)))() == 1
    assert od.GetOrder(uow)(owner, second.id).order.status is OrderStatus.EXPIRED

    with Session(engine) as s:
        types = [m.routing_key for m in s.exec(select(OutboxMessage)).all()]
    for expected in (
        "sales.order.placed.v1",
        "sales.order.paid.v1",
        "sales.sale.completed.v1",
        "sales.order.cancelled.v1",
        "sales.customer.changed.v1",
    ):
        assert expected in types


def test_reviews_and_invitations_persist(engine):
    from sales.application import reviews as rv

    class Mailer:
        def __init__(self):
            self.sent = []

        def send_review_invitation(self, *, order, shop, products, review_url):
            self.sent.append((order.number, tuple(products), review_url))

    uow = sql_uow_factory(engine)
    shop, product, variant, ev = _shop(uow, "Boutique Review")
    pj.OnShopChanged(uow)(ev("account.shop.updated.v1", {"country": "FR", "market": "europe"}))
    pj.OnSubscriptionChanged(uow)(
        ev(
            "account.subscription.changed.v1",
            {"status": "active", "features": ["payments.stripe"], "stripe_account_id": "acct_1Fr"},
        )
    )
    order = od.PlaceOrder(uow, GATEWAY, CLOCK)(
        shop, variant_id=variant, quantity=1, phone="+33612345678", name="Camille Durand",
        channel=Channel.WEB, delivery=ADDRESS, email="camille@example.com",
    )  # fmt: skip
    pj.OnReservation(uow)(
        ev(
            "inventory.reservation.held.v1",
            {"reference": str(order.id), "expires_at": (NOW + timedelta(minutes=20)).isoformat()},
        )
    )
    payment = od.StartPayment(uow, GATEWAY, CLOCK)(order.token, PaymentMethod.CARD)
    od.SandboxOutcome(uow, od.ConfirmPayment(uow, CLOCK))(order.token, payment.id, paid=True)

    submit = rv.SubmitReview(uow, CLOCK)
    submit(order.token, product, 5, "Superbe")
    submit(order.token, product, 4, None)  # edited, not duplicated
    page = rv.ListProductReviews(uow)(shop, product)
    assert page.summary.count == 1 and page.summary.average == 4.0
    assert page.reviews[0].author == "Camille D."
    form = rv.GetReviewForm(uow)(order.token)
    assert form.items[0].review is not None and form.items[0].review.rating == 4

    owner = Actor.for_role(new_id(), shop, Role.OWNER)
    review = rv.ListReviews(uow)(owner)[0][0]
    rv.HideReview(uow)(owner, review.id, True)
    assert rv.ListProductReviews(uow)(shop, product).summary.count == 0

    mailer = Mailer()
    later = FixedClock(NOW + timedelta(days=30))
    invite = rv.InviteReviewers(uow, mailer, later, "https://app.example")
    assert invite() >= 1 and invite() == 0
    assert any(url == f"https://app.example/review/{order.token}" for _, _, url in mailer.sent)
