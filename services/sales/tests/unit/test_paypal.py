import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from gnango_kernel.clock import FixedClock
from gnango_kernel.ids import new_id
from sales.application import orders as od
from sales.application import projections as pj
from sales.application.paypal_events import HandlePayPalEvent
from sales.domain.model import Channel, DeliveryAddress, OrderStatus, PaymentMethod, PaymentStatus
from sales.infrastructure.memory import InMemorySalesUow
from sales.infrastructure.paypal import PayPalGateway
from sales.infrastructure.stripe import RoutingGateway

SHOP, PRODUCT, VARIANT = new_id(), new_id(), new_id()
ADDRESS = DeliveryAddress.of(line="Rue 10, Médina", city="Paris", country="FR")
MERCHANT = "ABCDEFGH12345"
NOW = datetime(2026, 12, 12, 9, tzinfo=UTC)
CLOCK = FixedClock(NOW)


def event(type_, data, subject=None, version=1):
    return {"id": str(new_id()), "type": type_, "shopid": str(SHOP), "subject": str(subject or SHOP),
            "aggregateversion": version, "data": data}  # fmt: skip


class FakePayPal:
    """PayPal's REST API: token, order, capture, webhook verification."""

    def __init__(self):
        self.requests: list[httpx.Request] = []
        self.verified = True

    def client(self):
        def handler(request: httpx.Request) -> httpx.Response:
            self.requests.append(request)
            path = request.url.path
            if path.endswith("/oauth2/token"):
                return httpx.Response(200, json={"access_token": "tok"})
            if path.endswith("/verify-webhook-signature"):
                return httpx.Response(
                    200, json={"verification_status": "SUCCESS" if self.verified else "FAILURE"}
                )
            if path.endswith("/capture"):
                return httpx.Response(200, json=self.capture_body)
            return httpx.Response(
                201,
                json={"id": "5O190127TN364715T",
                      "links": [{"rel": "payer-action", "href": "https://www.paypal.com/checkoutnow?token=5O190127TN364715T"}]},
            )  # fmt: skip

        return httpx.Client(transport=httpx.MockTransport(handler))

    capture_body: dict = {}


@pytest.fixture
def uow():
    uow = InMemorySalesUow()
    pj.OnShopChanged(uow)(
        event("account.shop.updated.v1",
              {"name": "Boutique Claire", "currency": "EUR", "country": "FR", "market": "europe",
               "manual_payments": {"paypal": "claire@example.eu", "paypal_merchant_id": MERCHANT}})
    )  # fmt: skip
    pj.OnSubscriptionChanged(uow)(
        event("account.subscription.changed.v1", {"status": "active", "features": []})
    )
    pj.OnProductChanged(uow)(
        event("catalog.product.created.v1",
              {"name": "Écharpe", "images": [],
               "variants": [{"variant_id": str(VARIANT), "attributes": {},
                             "prices": [{"amount": 2500, "currency": "EUR"}]}]},
              subject=PRODUCT)
    )  # fmt: skip
    pj.OnStockChanged(uow)(
        event("inventory.stock.changed.v1",
              {"variant_id": str(VARIANT), "location_id": str(new_id()), "available": 9})
    )  # fmt: skip
    return uow


def build(uow, api):
    paypal = PayPalGateway("cid", "secret", "https://app.test", webhook_id="WH-1", client=api.client)
    gw = RoutingGateway({PaymentMethod.PAYPAL_CHECKOUT: paypal})
    order = od.PlaceOrder(uow, gw, CLOCK)(
        SHOP, variant_id=VARIANT, quantity=2, phone="+33612345678", name="Claire",
        channel=Channel.FACEBOOK, social_handle="claire", campaign_id=None, delivery=ADDRESS,
        email="buyer@example.eu",
    )  # fmt: skip
    pj.OnReservation(uow)(
        event("inventory.reservation.held.v1",
              {"reference": str(order.id), "expires_at": (NOW + timedelta(minutes=20)).isoformat()})
    )  # fmt: skip
    return paypal, gw, order


def completed(payment, **over):
    capture = {"id": "CAP1", "status": "COMPLETED", "custom_id": f"{SHOP}:{payment.id}",
               "amount": {"currency_code": "EUR", "value": "50.00"}}  # fmt: skip
    return capture | over


def approved(payment, paypal_order="5O190127TN364715T", merchant=MERCHANT):
    return {
        "event_type": "CHECKOUT.ORDER.APPROVED",
        "resource": {"id": paypal_order, "purchase_units": [
            {"custom_id": f"{SHOP}:{payment.id}", "payee": {"merchant_id": merchant}}]},
    }  # fmt: skip


def test_a_connected_shop_offers_paypal_confirmed_by_paypal_instead_of_the_manual_one(uow):
    api = FakePayPal()
    _, gw, _ = build(uow, api)
    page = od.GetStorefront(uow, gw, CLOCK)(SHOP, PRODUCT)
    assert PaymentMethod.PAYPAL_CHECKOUT in page.methods and PaymentMethod.PAYPAL not in page.methods


def test_a_shop_in_cfa_francs_is_not_offered_paypal(uow):
    _, gw, _ = build(uow, FakePayPal())
    pj.OnShopChanged(uow)(
        event("account.shop.updated.v1", {"currency": "XOF", "country": "SN", "market": "uemoa"}, version=2)
    )
    with uow(SHOP) as u:
        shop = u.shops.get(SHOP)
    assert PaymentMethod.PAYPAL_CHECKOUT not in od._methods(shop, gw, NOW)


def test_the_order_is_created_for_the_shops_merchant_then_captured_on_approval_and_the_sale_is_confirmed(uow):
    api = FakePayPal()
    paypal, gw, order = build(uow, api)
    payment = od.StartPayment(uow, gw, CLOCK)(order.token, PaymentMethod.PAYPAL_CHECKOUT)
    assert payment.checkout_url.startswith("https://www.paypal.com/checkoutnow")
    create = next(r for r in api.requests if r.url.path == "/v2/checkout/orders")
    sent = json.loads(create.content)
    assert sent["purchase_units"][0]["payee"] == {"merchant_id": MERCHANT}
    assert sent["purchase_units"][0]["amount"] == {"currency_code": "EUR", "value": "50.00"}
    assert create.headers["paypal-auth-assertion"].endswith(".") and create.headers["paypal-request-id"]

    api.capture_body = {
        "status": "COMPLETED",
        "payer": {"email_address": "Buyer@Example.eu", "name": {"given_name": "Claire", "surname": "D"}},
        "purchase_units": [{"payments": {"captures": [completed(payment)]}}],
    }
    confirm = od.ConfirmPayment(uow, CLOCK)
    handler = HandlePayPalEvent(uow, confirm, paypal.capture)
    assert handler(approved(payment)) == "confirmed"
    with uow(SHOP) as u:
        assert u.payments.get(payment.id).status is PaymentStatus.CONFIRMED
        assert u.orders.get(order.id).status is OrderStatus.PAID
    assert handler(approved(payment)) == "already"  # PayPal retries


def test_an_approval_for_another_merchant_or_a_wrong_amount_confirms_nothing(uow):
    api = FakePayPal()
    paypal, gw, order = build(uow, api)
    payment = od.StartPayment(uow, gw, CLOCK)(order.token, PaymentMethod.PAYPAL_CHECKOUT)
    handler = HandlePayPalEvent(uow, od.ConfirmPayment(uow, CLOCK), paypal.capture)
    assert handler(approved(payment, merchant="SOMEONEELSE99")) == "ignored"
    assert handler(approved(payment, paypal_order="OTHER")) == "ignored"
    wrong = completed(payment, amount={"currency_code": "EUR", "value": "1.00"})
    assert handler({"event_type": "PAYMENT.CAPTURE.COMPLETED", "resource": wrong}) == "ignored"
    good = completed(payment)
    assert handler({"event_type": "PAYMENT.CAPTURE.COMPLETED", "resource": good}) == "confirmed"


def test_a_denied_capture_fails_the_payment_and_a_bad_signature_is_refused(uow):
    api = FakePayPal()
    paypal, gw, order = build(uow, api)
    payment = od.StartPayment(uow, gw, CLOCK)(order.token, PaymentMethod.PAYPAL_CHECKOUT)
    handler = HandlePayPalEvent(uow, od.ConfirmPayment(uow, CLOCK), paypal.capture)
    assert handler({"event_type": "PAYMENT.CAPTURE.DENIED", "resource": completed(payment)}) == "failed"
    assert paypal.verify_webhook({"paypal-transmission-id": "x"}, {"id": "e"}) is True
    api.verified = False
    assert paypal.verify_webhook({"paypal-transmission-id": "x"}, {"id": "e"}) is False
