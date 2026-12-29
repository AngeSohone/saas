from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from gnango_kernel.clock import FixedClock
from gnango_kernel.errors import AlreadyExists, NotFound, PermissionDenied
from gnango_kernel.ids import new_id
from gnango_kernel.money import Currency, Money
from gnango_kernel.permissions import Actor, Permission, Role
from sales.application import customers as cu
from sales.application import orders as od
from sales.application import projections as pj
from sales.domain.model import (
    Channel,
    DeliveryAddress,
    InsufficientStock,
    OrderStatus,
    PaymentMethod,
    PaymentStatus,
)
from sales.domain.phone import InvalidPhone, mask_phone, normalise_phone
from sales.infrastructure.gateways import NoGateway, SandboxGateway
from sales.infrastructure.memory import InMemorySalesUow
from sales.infrastructure.receipt_pdf import PdfReceipts, money

SHOP = new_id()
ADDRESS = DeliveryAddress.of(line="Rue 10, Médina", city="Dakar", country="SN")
OWNER = Actor.for_role(new_id(), SHOP, Role.OWNER)
VENDOR = Actor.for_role(new_id(), SHOP, Role.VENDOR)
NOW = datetime(2026, 12, 6, 9, tzinfo=UTC)
CLOCK = FixedClock(NOW)
NOW_ISO = NOW.isoformat()
GATEWAY = SandboxGateway("http://web")
PRODUCT, WAX, WAX_BLUE = new_id(), new_id(), new_id()


LOCATION = new_id()


def event(type_, data, subject=None, version=1):
    return {
        "id": str(new_id()),
        "type": type_,
        "shopid": str(SHOP),
        "subject": str(subject or SHOP),
        "aggregateversion": version,
        "data": data,
    }


@pytest.fixture
def uow():
    uow = InMemorySalesUow()
    pj.OnShopChanged(uow)(
        event(
            "account.shop.updated.v1",
            {"name": "Boutique Awa", "currency": "XOF", "country": "CI", "market": "uemoa"},
        )
    )
    pj.OnSubscriptionChanged(uow)(
        event(
            "account.subscription.changed.v1",
            {"plan": "standard", "status": "active", "ends_at": "2027-12-31T00:00:00+00:00",
             "features": ["payments.spi", "social.share"]},
        )
    )  # fmt: skip
    pj.OnProductChanged(uow)(
        event(
            "catalog.product.created.v1",
            {
                "name": "Wax Vlisco",
                "images": ["http://img/1.jpg"],
                "variants": [
                    {"variant_id": str(WAX), "attributes": {"couleur": "Rouge"},
                     "prices": [{"amount": 15000, "currency": "XOF"}]},
                    {"variant_id": str(WAX_BLUE), "attributes": {"couleur": "Bleu"},
                     "prices": [{"amount": 16000, "currency": "XOF"}]},
                ],
            },
            subject=PRODUCT,
        )
    )  # fmt: skip
    pj.OnStockChanged(uow)(
        event(
            "inventory.stock.changed.v1",
            {"variant_id": str(WAX), "location_id": str(LOCATION), "available": 4},
        )
    )
    return uow


def place(uow, channel=Channel.FACEBOOK, handle="awa.k", quantity=2, phone="07 01 02 03 04"):
    return od.PlaceOrder(uow, GATEWAY, CLOCK)(
        SHOP, variant_id=WAX, quantity=quantity, phone=phone, name="Awa Koné",
        channel=channel, social_handle=handle, campaign_id=None, delivery=ADDRESS,
    )  # fmt: skip


def held(uow, order):
    pj.OnReservation(uow)(
        event(
            "inventory.reservation.held.v1",
            {"reference": str(order.id), "expires_at": (NOW + timedelta(minutes=20)).isoformat()},
        )
    )


def test_phone_numbers_are_stored_in_e164_with_the_shop_country():
    assert normalise_phone("07 01 02 03 04", "CI") == "+2250701020304"
    assert normalise_phone("0033 6 12 34 56 78", "CI") == "+33612345678"
    assert mask_phone("+2250701020304") == "+225 •• •• 03 04"
    with pytest.raises(InvalidPhone):
        normalise_phone("123", "CI")


def test_the_payment_page_shows_prices_availability_and_methods_of_the_market(uow):
    page = od.GetStorefront(uow, GATEWAY, CLOCK)(SHOP, PRODUCT)
    assert page.shop.name == "Boutique Awa"
    assert [(v.label, v.price, v.available) for v in page.variants] == [
        ("Rouge", Money(15000, Currency.XOF), True),
        ("Bleu", Money(16000, Currency.XOF), False),
    ]
    assert page.methods == [PaymentMethod.SPI]  # UEMOA: SPI (ADR-0010)
    assert od.GetStorefront(uow, NoGateway(), CLOCK)(SHOP, PRODUCT).methods == []
    with pytest.raises(NotFound):
        od.GetStorefront(uow, GATEWAY, CLOCK)(SHOP, new_id())


def test_an_online_order_is_held_paid_and_gets_a_numbered_receipt(uow):
    order = place(uow)
    assert (order.number, order.status, order.total) == (
        "C-000001",
        OrderStatus.PLACED,
        Money(30000, Currency.XOF),
    )
    assert order.buyer.phone == "+2250701020304" and order.buyer.social_handle == "awa.k"
    placed = [e for e in uow.published if e.TYPE == "sales.order.placed.v1"]
    assert placed[0].lines == [{"variant_id": str(WAX), "quantity": 2}]

    with pytest.raises(od.InvalidOrderState):  # not held yet
        od.StartPayment(uow, GATEWAY, CLOCK)(order.token, PaymentMethod.SPI)
    held(uow, order)
    with pytest.raises(od.PaymentUnavailable):  # card is for shops outside the UEMOA
        od.StartPayment(uow, GATEWAY, CLOCK)(order.token, PaymentMethod.CARD)
    payment = od.StartPayment(uow, GATEWAY, CLOCK)(order.token, PaymentMethod.SPI)
    assert payment.checkout_url == f"http://web/pay/sandbox/{payment.id}?t={order.token}"
    assert od.StartPayment(uow, GATEWAY, CLOCK)(order.token, PaymentMethod.SPI).id == payment.id

    confirm = od.ConfirmPayment(uow, CLOCK)
    od.SandboxOutcome(uow, confirm)(order.token, payment.id, paid=True)
    od.SandboxOutcome(uow, confirm)(order.token, payment.id, paid=True)  # provider retry: once
    view = od.GetPublicOrder(uow, GATEWAY, CLOCK)(order.token)
    assert view.order.status is OrderStatus.PAID
    assert [p.status for p in view.payments] == [PaymentStatus.CONFIRMED]
    sale = view.sale
    assert (sale.receipt_number, sale.channel, sale.buyer.social_handle) == (
        "2026-000001",
        Channel.FACEBOOK,
        "awa.k",
    )
    assert od.GetReceipt(uow)(sale.token)[0].id == sale.id
    assert uow.event_types().count("sales.sale.completed.v1") == 1
    assert "sales.order.paid.v1" in uow.event_types()

    [customer] = cu.ListCustomers(uow)(VENDOR, q="0701020304", after=None, limit=10)
    assert (customer.name, customer.socials, customer.orders_count, customer.total_spent) == (
        "Awa Koné",
        {"facebook": "awa.k"},
        1,
        Money(30000, Currency.XOF),
    )
    _, pdf = od.ReceiptPdf(od.GetReceipt(uow), PdfReceipts())(sale.token)
    assert pdf.startswith(b"%PDF")


def test_out_of_stock_orders_cannot_be_paid(uow):
    order = place(uow)
    pj.OnReservation(uow)(
        event("inventory.reservation.refused.v1", {"reference": str(order.id),
              "shortages": [{"variant_id": str(WAX), "requested": 2, "available": 1}]})
    )  # fmt: skip
    view = od.GetPublicOrder(uow, GATEWAY, CLOCK)(order.token)
    assert view.order.status is OrderStatus.OUT_OF_STOCK and view.order.shortages[0]["available"] == 1
    with pytest.raises(od.InvalidOrderState):
        od.StartPayment(uow, GATEWAY, CLOCK)(order.token, PaymentMethod.SPI)


def test_unpaid_orders_expire_and_give_their_units_back(uow):
    order = place(uow)
    held(uow, order)
    assert od.ExpireOrders(uow, FixedClock(NOW + timedelta(minutes=10)))() == 0
    assert od.ExpireOrders(uow, FixedClock(NOW + timedelta(minutes=21)))() == 1
    assert od.GetOrder(uow)(OWNER, order.id).order.status is OrderStatus.EXPIRED
    [cancelled] = [e for e in uow.published if e.TYPE == "sales.order.cancelled.v1"]
    assert cancelled.reason == "expired"


def test_a_payment_in_progress_keeps_the_order_open(uow):
    order = place(uow)
    held(uow, order)
    payment = od.StartPayment(uow, GATEWAY, CLOCK)(order.token, PaymentMethod.SPI)
    assert od.ExpireOrders(uow, FixedClock(NOW + timedelta(minutes=30)))() == 1
    assert od.GetOrder(uow)(OWNER, order.id).order.status is OrderStatus.AWAITING_PAYMENT
    with pytest.raises(od.InvalidOrderState):
        od.CancelOrder(uow)(VENDOR, order.id)
    od.ConfirmPayment(uow, CLOCK)(SHOP, payment.id, paid=False)
    assert od.CancelOrder(uow)(VENDOR, order.id).status is OrderStatus.CANCELLED


def test_social_orders_keep_the_buyers_account(uow):
    with pytest.raises(od.SocialAccountRequired):
        place(uow, channel=Channel.INSTAGRAM, handle=" ")
    whatsapp = place(uow, channel=Channel.WHATSAPP, handle=None)
    assert whatsapp.buyer.social_handle == "+2250701020304"  # the number is the account
    tiktok = place(uow, channel=Channel.TIKTOK, handle="@awa_k")
    [customer] = cu.ListCustomers(uow)(OWNER, q="Awa", after=None, limit=10)
    assert customer.socials == {"tiktok": "awa_k"}
    assert tiktok.number == "C-000002"
    with pytest.raises(od.DomainError):
        place(uow, quantity=21)  # the public page cannot hold the whole stock


def test_a_sale_in_the_shop_is_paid_at_once(uow):
    pj.OnStockChanged(uow)(
        event(
            "inventory.stock.changed.v1",
            {"variant_id": str(WAX_BLUE), "location_id": str(new_id()), "available": 4},
        )
    )
    sale = od.RecordShopSale(uow, CLOCK)(
        VENDOR,
        lines=[od.ShopSaleLine(WAX, 1), od.ShopSaleLine(WAX_BLUE, 2, Money(15000, Currency.XOF))],
        phone="0102030405",
        name="Moussa",
        method=PaymentMethod.CASH,
    )
    assert (sale.receipt_number, sale.total, sale.channel) == (
        "2026-000001",
        Money(45000, Currency.XOF),
        Channel.STORE,
    )
    assert sale.sold_by == VENDOR.user_id
    types = uow.event_types()
    assert "sales.order.placed.v1" not in types and "sales.order.paid.v1" in types
    assert [s.id for s in od.ListSales(uow)(OWNER)] == [sale.id]
    with pytest.raises(od.DomainError):
        od.RecordShopSale(uow, CLOCK)(VENDOR, lines=[od.ShopSaleLine(WAX, 1)], phone="0102030405",
                                      name="Moussa", method=PaymentMethod.SPI)  # fmt: skip


def test_the_customer_book(uow):
    awa = cu.CreateCustomer(uow, CLOCK)(
        VENDOR, phone="0701020304", name="Awa", socials={"instagram": "@awa", "tiktok": ""}, notes="taille M"
    )
    assert (awa.phone, awa.socials) == ("+2250701020304", {"instagram": "awa"})
    with pytest.raises(AlreadyExists):
        cu.CreateCustomer(uow, CLOCK)(VENDOR, phone="+225 07 01 02 03 04", name="Autre")
    updated = cu.UpdateCustomer(uow)(
        VENDOR, awa.id, expected_version=awa.version, name="Awa Koné", email="awa@exemple.ci",
        socials={"facebook": "awa.kone"}, notes=None,
    )  # fmt: skip
    assert (updated.name, updated.socials, updated.version) == ("Awa Koné", {"facebook": "awa.kone"}, 2)
    place(uow)  # her next order adds the account it came from
    assert cu.GetCustomer(uow)(OWNER, awa.id).socials == {"facebook": "awa.k"}
    stranger = Actor(new_id(), SHOP, Role.VENDOR, frozenset({Permission.CATALOG_READ}))
    with pytest.raises(PermissionDenied):
        cu.ListCustomers(uow)(stranger, q=None, after=None, limit=10)
    assert UUID(str(awa.id))


def test_money_on_receipts():
    assert money(Money(1500000, Currency.XOF)) == "1 500 000 F CFA"
    assert money(Money(2287, Currency.EUR)) == "22,87 EUR"


def subscription(uow, version, **data):
    base = {"plan": "standard", "status": "active", "ends_at": "2027-12-31T00:00:00+00:00",
            "features": ["payments.spi"]}  # fmt: skip
    pj.OnSubscriptionChanged(uow)(event("account.subscription.changed.v1", {**base, **data}, version=version))


def test_no_online_payment_and_no_order_until_an_admin_approves_the_shop_payouts(uow):
    subscription(uow, 5, features=["social.share"])  # payout account submitted, not checked yet
    assert od.GetStorefront(uow, GATEWAY, CLOCK)(SHOP, PRODUCT).methods == []
    with pytest.raises(od.PaymentUnavailable):
        place(uow)  # refused before anything is reserved or kept about the customer

    subscription(uow, 6)  # the admin checked the SPI merchant id
    assert od.GetStorefront(uow, GATEWAY, CLOCK)(SHOP, PRODUCT).methods == [PaymentMethod.SPI]
    order = place(uow)
    held(uow, order)

    subscription(uow, 7, features=[])  # the owner changed the payout account: paused again
    assert od.GetPublicOrder(uow, GATEWAY, CLOCK)(order.token).methods == []
    with pytest.raises(od.PaymentUnavailable):
        od.StartPayment(uow, GATEWAY, CLOCK)(order.token, PaymentMethod.SPI)


def test_a_suspended_or_ended_plan_closes_online_payment_even_without_a_new_event(uow):
    subscription(uow, 5, status="suspended")
    assert od.GetStorefront(uow, GATEWAY, CLOCK)(SHOP, PRODUCT).methods == []
    subscription(uow, 6, ends_at=(NOW - timedelta(minutes=1)).isoformat())  # the period ran out
    assert od.GetStorefront(uow, GATEWAY, CLOCK)(SHOP, PRODUCT).methods == []


def test_a_late_subscription_event_does_not_undo_a_newer_one(uow):
    subscription(uow, 9, features=[])  # payouts paused
    subscription(uow, 8)  # older event, delivered late
    assert od.GetStorefront(uow, GATEWAY, CLOCK)(SHOP, PRODUCT).methods == []


def stock_now(uow, variant, available, version):
    pj.OnStockChanged(uow)(
        event(
            "inventory.stock.changed.v1",
            {"variant_id": str(variant), "location_id": str(LOCATION), "available": available},
            version=version,
        )
    )


def test_a_shop_sale_beyond_the_stock_is_refused_and_nothing_is_recorded(uow):
    with pytest.raises(InsufficientStock) as refused:
        od.RecordShopSale(uow, CLOCK)(
            VENDOR, lines=[od.ShopSaleLine(WAX, 5)], phone="770000000", name="Awa", method=PaymentMethod.CASH
        )
    assert refused.value.code == "INSUFFICIENT_STOCK"
    assert refused.value.shortages == [{"variant_id": str(WAX), "requested": 5, "available": 4}]
    assert (
        "sales.order.paid.v1" not in uow.event_types() and "sales.sale.completed.v1" not in uow.event_types()
    )


def test_an_order_paid_after_its_hold_ended_with_no_stock_left_is_not_a_sale(uow):
    order = place(uow)
    held(uow, order)
    payment = od.StartPayment(uow, GATEWAY, CLOCK)(order.token, PaymentMethod.SPI)
    # inventory let the units go at the deadline, and they were sold over the counter meanwhile
    pj.OnReservation(uow)(
        event("inventory.reservation.expired.v1", {"reference": str(order.id), "lines": []})
        | {"time": NOW_ISO}
    )
    stock_now(uow, WAX, 0, version=2)
    od.SandboxOutcome(uow, od.ConfirmPayment(uow, CLOCK))(order.token, payment.id, paid=True)

    view = od.GetPublicOrder(uow, GATEWAY, CLOCK)(order.token)
    assert (view.order.status, view.order.closed_reason, view.order.shortages) == (
        OrderStatus.OUT_OF_STOCK,
        "paid_out_of_stock",
        [{"variant_id": str(WAX), "requested": 2, "available": 0}],
    )
    assert view.order.paid_at is not None and view.sale is None  # the money arrived: the owner refunds it
    assert [p.status for p in view.payments] == [PaymentStatus.CONFIRMED]
    assert "sales.order.out-of-stock.v1" in uow.event_types()
    assert "sales.order.paid.v1" not in uow.event_types()


def test_an_order_paid_after_its_hold_ended_is_a_sale_while_the_units_are_still_there(uow):
    order = place(uow)
    held(uow, order)
    payment = od.StartPayment(uow, GATEWAY, CLOCK)(order.token, PaymentMethod.SPI)
    pj.OnReservation(uow)(
        event("inventory.reservation.expired.v1", {"reference": str(order.id), "lines": []})
        | {"time": NOW_ISO}
    )
    od.SandboxOutcome(uow, od.ConfirmPayment(uow, CLOCK))(order.token, payment.id, paid=True)
    view = od.GetPublicOrder(uow, GATEWAY, CLOCK)(order.token)
    assert view.order.status is OrderStatus.PAID and view.sale is not None
